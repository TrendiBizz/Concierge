"""Tenant-scoped owner authentication. Opaque tokens are stored only as SHA-256 hashes.
No invitations or recovery tokens are emailed automatically.
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timezone

from fastapi import Cookie, Header, HTTPException, Request
from . import db
from .config import get_settings

ROLES = {"viewer": 0, "editor": 1, "owner": 2}
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
ITERATIONS = 600_000

# An account opened from a one-click link never sets a password. The column is NOT NULL and
# verify_password rejects anything that is not a pbkdf2 digest, so a marker is enough: no
# password can ever match it. The customer never sees a password field again.
NO_PASSWORD = "no-password"
# Every session also checks current entitlements on each operation.
SESSION_DAYS = 1


def invitation_link(token: str) -> str:
    # Fragment is never sent to the server or included in HTTP access logs.
    return get_settings().onboarding_url + "#invite=" + token


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def password_hash(password: str) -> str:
    if len(password) < 12 or len(password) > 256:
        raise ValueError("Password must contain 12-256 characters")
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITERATIONS)
    return f"pbkdf2_sha256:{ITERATIONS}:{salt.hex()}:{derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        kind, rounds, salt, expected = stored.split(":")
        if kind != "pbkdf2_sha256":
            return False
        computed = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), int(rounds))
        return hmac.compare_digest(computed, bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False


def clean_email(email: str) -> str:
    value = email.strip().lower()
    if len(value) > 320 or not EMAIL.fullmatch(value):
        raise ValueError("Invalid email")
    return value


async def make_invite(tenant_id, email: str, role: str, purpose: str = "invite") -> str:
    if role not in ROLES or purpose not in ("invite", "recovery"):
        raise ValueError("Invalid role or purpose")
    email = clean_email(email)
    token = secrets.token_urlsafe(32)
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            if purpose == "recovery":
                user = await conn.fetchrow("SELECT role FROM tenant_users WHERE tenant_id=$1 AND email=$2 AND active", tenant_id, email)
                if not user:
                    raise ValueError("Active user not found")
                role = user["role"]
            # Deliberately NO invalidation of earlier links. Minting one used to mark every previous
            # unused link as used, so an operator who re-sent a link silently killed the one the
            # customer already had — which is exactly how Conrad's emailed link died on 13 Nov (an
            # operator minted a fresh one to check the deploy). Links are single-use and expire; a
            # replacement adds a way in, it does not take the old one away.
            await conn.execute(
                "INSERT INTO tenant_invites(tenant_id,email,role,purpose,token_hash,expires_at) "
                "VALUES($1,$2,$3,$4,$5,now()+interval '24 hours')",
                tenant_id, email, role, purpose, digest(token),
            )
    return token


async def owner_link(tenant_id, email: str) -> dict:
    """Give an operator a working link for a client's owner, whether or not one exists yet.

    `recovery` deliberately refuses to invent a user. That is right for "I lost my password" and
    wrong for the operator's real first step — creating a client and handing the owner their way in.
    On 13 Nov a brand-new tenant answered "Active user not found" and the owner could not be given
    access at all, so onboarding could not start.
    """
    email = clean_email(email)
    user = await db.pool().fetchrow(
        "SELECT role FROM tenant_users WHERE tenant_id=$1 AND email=$2 AND active", tenant_id, email)
    if user:
        token = await make_invite(tenant_id, email, user["role"], "recovery")
        return {"token": token, "purpose": "recovery", "role": user["role"]}
    token = await make_invite(tenant_id, email, "owner", "invite")
    return {"token": token, "purpose": "invite", "role": "owner"}


async def redeem(token: str, password: str) -> dict:
    pwd = password_hash(password)
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            invitation = await conn.fetchrow(
                "SELECT i.*,t.slug AS tenant_slug FROM tenant_invites i "
                "JOIN tenants t ON t.id=i.tenant_id "
                "WHERE i.token_hash=$1 AND i.used_at IS NULL "
                "AND i.expires_at>now() FOR UPDATE OF i", digest(token),
            )
            if not invitation:
                raise ValueError("Invalid or expired invitation")
            existing = await conn.fetchrow(
                "SELECT id, active FROM tenant_users WHERE tenant_id=$1 AND email=$2",
                invitation["tenant_id"], invitation["email"],
            )
            if invitation["purpose"] == "recovery" and not existing:
                raise ValueError("Account no longer exists")
            if existing and not dict(existing).get("active", True) and invitation["purpose"] != "invite":
                raise ValueError("Account has been deactivated")
            # A valid invitation for an account that already exists must sign them in, not fail.
            # On 14 Nov that check raised "Account already exists" for support@trendibizz.com because
            # an operator link had already created the user, and the endpoint reported it as "this
            # link has expired or has already been used" — a valid, unused link refusing to work.
            if existing:
                await conn.execute(
                    "UPDATE tenant_users SET password_hash=$2, active=true WHERE id=$1",
                    existing["id"], pwd,
                )
                user_id = existing["id"]
                await conn.execute("DELETE FROM tenant_sessions WHERE user_id=$1", user_id)
            else:
                user_id = await conn.fetchval(
                    "INSERT INTO tenant_users(tenant_id,email,role,password_hash) "
                    "VALUES($1,$2,$3,$4) RETURNING id",
                    invitation["tenant_id"], invitation["email"], invitation["role"], pwd,
                )
            await conn.execute("UPDATE tenant_invites SET used_at=now() WHERE id=$1", invitation["id"])
    return {"email": invitation["email"], "role": invitation["role"],
            "slug": invitation["tenant_slug"]}


GRACE_MINUTES = 30


def invite_still_good(used_at, now, grace_minutes: int = GRACE_MINUTES) -> bool:
    """A link may be redeemed again briefly after its first use.

    A browser can fire the exchange twice — a second render, a pre-render, a reload after the
    fragment was already consumed — and the second request used to answer "expired", replacing the
    successful sign-in with an error page. That is what Conrad saw twice on 13 Nov. The window is
    short: after it, the link is dead.
    """
    if used_at is None:
        return True
    try:
        return (now - used_at).total_seconds() <= grace_minutes * 60
    except TypeError:
        return False


CODE_MINUTES = 10


async def make_code(tenant_id, email: str, role: str, avoid: set[str] | None = None) -> str:
    """A six-digit sign-in code, delivered by email.

    Needed because an installed web app has its own storage and the one-click link opens in the
    browser, not in the app: a customer who installed Concierge could not get signed in without
    pasting a URL. A code is typed where they already are.

    Stored as a digest, single use, ten minutes. Reusing `tenant_invites` keeps one expiry, one
    revocation path and one redemption (accept_invite) instead of a second parallel auth system.
    """
    avoid = avoid or set()
    for _ in range(20):
        code = f"{secrets.randbelow(1_000_000):06d}"
        if code not in avoid:
            break
    else:  # pragma: no cover - 20 collisions in a million is not a real path
        raise ValueError("Could not allocate a sign-in code")
    await db.pool().execute(
        "INSERT INTO tenant_invites(tenant_id,email,role,purpose,token_hash,expires_at) "
        "VALUES($1,$2,$3,'code',$4,now()+make_interval(mins=>$5))",
        tenant_id, clean_email(email), role, digest(code), CODE_MINUTES,
    )
    return code


INSTALL_MINUTES = 60


async def make_install_ticket(tenant_id, email: str, role: str) -> str:
    """A one-hour sign-in ticket for the install QR.

    A phone app installed to the home screen has its own storage, so nothing the browser holds
    reaches it. The ticket rides inside the installed app's start URL instead: the QR is shown to
    someone who is already signed in, the phone installs from it, and the app signs itself in on
    first launch — nothing to paste. Same table and redemption as a link (accept_invite), but an
    hour instead of a day, because a ticket sits on a screen.
    """
    token = secrets.token_urlsafe(32)
    await db.pool().execute(
        "INSERT INTO tenant_invites(tenant_id,email,role,purpose,token_hash,expires_at) "
        "VALUES($1,$2,$3,'recovery',$4,now()+make_interval(mins=>$5))",
        tenant_id, clean_email(email), role, digest(token), INSTALL_MINUTES,
    )
    return token


def code_already_used(purpose: str, used_at) -> bool:
    """A code is single use, with no grace window. A link keeps its grace; a code does not."""
    return purpose == "code" and used_at is not None


async def accept_invite(token: str, *, expected_email: str | None = None,
                        expected_purpose: str | None = None) -> dict:
    """Sign someone in from their one-click link or six-digit code; no password is created or asked for.

    The link is single use and expires in 24 hours. It arrives in the URL *fragment*, so a mail
    scanner that pre-fetches the message cannot consume it: only the browser's JavaScript POST
    redeems it, and the token never appears in a server access log.

    When redeeming a six-digit code, callers MUST pass both `expected_email` and
    `expected_purpose="code"` so a code can never be redeemed across accounts or through link paths.
    """
    bound_email = clean_email(expected_email) if expected_email is not None else None
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            if bound_email is not None or expected_purpose is not None:
                clauses = ["i.token_hash=$1"]
                params: list = [digest(token)]
                if bound_email is not None:
                    params.append(bound_email)
                    clauses.append(f"i.email=${len(params)}")
                if expected_purpose is not None:
                    params.append(expected_purpose)
                    clauses.append(f"i.purpose=${len(params)}")
                invitation = await conn.fetchrow(
                    "SELECT i.*,t.slug AS tenant_slug FROM tenant_invites i "
                    "JOIN tenants t ON t.id=i.tenant_id "
                    f"WHERE {' AND '.join(clauses)} ORDER BY i.created_at DESC LIMIT 1 FOR UPDATE OF i",
                    *params,
                )
            else:
                invitation = await conn.fetchrow(
                    "SELECT i.*,t.slug AS tenant_slug FROM tenant_invites i "
                    "JOIN tenants t ON t.id=i.tenant_id "
                    "WHERE i.token_hash=$1 FOR UPDATE OF i", digest(token),
                )
            if not invitation:
                # Mail clients wrap long URLs, and people paste half a link. Saying "expired" to a
                # clipped link sends them to ask for a replacement that will be clipped the same way.
                raise ValueError("Link not recognised")
            if expected_purpose is not None and invitation["purpose"] != expected_purpose:
                raise ValueError("Link not recognised")
            if expected_purpose is None and invitation["purpose"] == "code":
                raise ValueError("Link not recognised")
            if bound_email is not None and (invitation["email"] or "").strip().lower() != bound_email:
                raise ValueError("Link not recognised")
            expires_at = invitation["expires_at"] if "expires_at" in invitation.keys() else None
            if expires_at is not None and expires_at <= datetime.now(timezone.utc):
                raise ValueError("This link has expired")
            # The 30-minute grace exists so a double-fired browser exchange does not turn a
            # successful link sign-in into an error. A six-digit code gets no grace: a replayed
            # code is a code someone else may have seen.
            if code_already_used(invitation["purpose"], invitation["used_at"]):
                raise ValueError("That code has already been used. Ask for a new one.")
            if not invite_still_good(invitation["used_at"], datetime.now(timezone.utc)):
                raise ValueError("This link has already been used")
            existing = await conn.fetchrow(
                "SELECT id, active FROM tenant_users WHERE tenant_id=$1 AND email=$2",
                invitation["tenant_id"], invitation["email"],
            )
            if invitation["purpose"] == "recovery" and not existing:
                raise ValueError("Account no longer exists")
            if existing and not dict(existing).get("active", True) and invitation["purpose"] != "invite":
                raise ValueError("Account has been deactivated")
            # A valid invitation for an account that already exists must sign them in, not fail.
            # On 14 Nov that check raised "Account already exists" for support@trendibizz.com because
            # an operator link had already created the user, and the endpoint reported it as "this
            # link has expired or has already been used" — a valid, unused link refusing to work.
            if existing:
                user_id = existing["id"]
                await conn.execute("UPDATE tenant_users SET active=true WHERE id=$1", user_id)
                # Do NOT drop their other sessions. This used to run
                # `DELETE FROM tenant_sessions WHERE user_id=$1`, so a customer who clicked their
                # link a second time (refresh, or the same email on the phone after using the
                # desktop) was silently signed out of the tab they were working in. On 14 Nov that
                # killed ACME's first session the moment the link was used again. Expired sessions
                # are pruned instead; live ones are left alone.
            else:
                user_id = await conn.fetchval(
                    "INSERT INTO tenant_users(tenant_id,email,role,password_hash) "
                    "VALUES($1,$2,$3,$4) RETURNING id",
                    invitation["tenant_id"], invitation["email"], invitation["role"], NO_PASSWORD,
                )
            await conn.execute(
                "UPDATE tenant_invites SET used_at=COALESCE(used_at, now()) WHERE id=$1",
                invitation["id"],
            )
            await conn.execute(
                "DELETE FROM tenant_sessions WHERE user_id=$1 AND expires_at < now()", user_id)
            mfa_row = await conn.fetchrow(
                "SELECT totp_enabled FROM tenant_user_mfa WHERE user_id=$1", user_id
            )
            pk_count = await conn.fetchval(
                "SELECT count(*) FROM tenant_user_passkeys WHERE user_id=$1", user_id
            )
            methods: list[str] = []
            if mfa_row is not None and "totp_enabled" in mfa_row.keys() and mfa_row["totp_enabled"] is True:
                methods.append("totp")
            if isinstance(pk_count, int) and pk_count > 0:
                methods.append("passkey")
            if methods:
                mfa_token = secrets.token_urlsafe(32)
                await conn.execute(
                    "INSERT INTO tenant_mfa_challenges(token_hash, user_id, expires_at) "
                    "VALUES($1, $2, now() + interval '5 minutes')",
                    digest(mfa_token), user_id,
                )
                return {
                    "mfa_required": True,
                    "mfa_token": mfa_token,
                    "methods": methods,
                    "email": invitation["email"],
                    "role": invitation["role"],
                    "slug": invitation["tenant_slug"],
                }
            session = secrets.token_urlsafe(32)
            await conn.execute(
                "INSERT INTO tenant_sessions(user_id,token_hash,expires_at) "
                "VALUES($1,$2,now()+make_interval(days=>$3::int))",
                user_id, digest(session), SESSION_DAYS,
            )
    return {"access_token": session, "token_type": "bearer",
            "expires_in": SESSION_DAYS * 86400, "email": invitation["email"],
            "role": invitation["role"], "slug": invitation["tenant_slug"]}


async def issue_session_for_user(user_id, email: str, role: str, slug: str) -> dict:
    """Issue a fresh time-limited session token for an already-authenticated user (e.g. post-MFA/passkey)."""
    session = secrets.token_urlsafe(32)
    await db.pool().execute(
        "DELETE FROM tenant_sessions WHERE user_id=$1 AND expires_at < now()", user_id
    )
    await db.pool().execute(
        "INSERT INTO tenant_sessions(user_id,token_hash,expires_at) "
        "VALUES($1,$2,now()+make_interval(days=>$3::int))",
        user_id, digest(session), SESSION_DAYS,
    )
    return {
        "access_token": session,
        "token_type": "bearer",
        "expires_in": SESSION_DAYS * 86400,
        "email": email,
        "role": role,
        "slug": slug,
    }


async def account_emails(email: str) -> list[dict]:
    """Every active account for one address. Usually one; never assume it."""
    rows = await db.pool().fetch(
        "SELECT u.tenant_id,u.email,u.role,t.slug,t.name FROM tenant_users u "
        "JOIN tenants t ON t.id=u.tenant_id WHERE u.email=$1 AND u.active",
        clean_email(email),
    )
    return [dict(row) for row in rows]


async def allow_login_attempt(ip: str, slug: str, email: str) -> bool:
    """Atomic shared-DB throttle, per IP and per (IP,tenant,email) pair.

    Count attempts even on success; never trust forwarded IP headers.
    A database failure fails closed rather than bypassing the limiter.
    """
    identities = ("ip:" + ip, "identity:" + ip + ":" + slug.lower() + ":" + email.lower())
    async with db.pool().acquire() as conn:
        async with conn.transaction():
            for identity in identities:
                key = digest(identity)
                attempts = await conn.fetchval(
                    """INSERT INTO owner_login_limits(key_hash,attempts,window_until)
                       VALUES ($1,1,now()+interval '5 minutes')
                       ON CONFLICT (key_hash) DO UPDATE SET
                         attempts=CASE WHEN owner_login_limits.window_until<=now()
                           THEN 1 ELSE owner_login_limits.attempts+1 END,
                         window_until=CASE WHEN owner_login_limits.window_until<=now()
                           THEN now()+interval '5 minutes'
                           ELSE owner_login_limits.window_until END
                       RETURNING attempts""", key,
                )
                if attempts > 8:
                    return False
    return True


async def login_for_tenant(slug: str, email: str, password: str) -> str | None:
    email = clean_email(email)
    user = await db.pool().fetchrow(
        "SELECT u.id,u.password_hash FROM tenant_users u JOIN tenants t ON t.id=u.tenant_id "
        "WHERE t.slug=$1 AND u.email=$2 AND u.active", slug, email,
    )
    if not user or not verify_password(password, user["password_hash"]):
        return None
    token = secrets.token_urlsafe(32)
    await db.pool().execute(
        "INSERT INTO tenant_sessions(user_id,token_hash,expires_at) "
        "VALUES($1,$2,now()+interval '12 hours')", user["id"], digest(token),
    )
    return token


SESSION_COOKIE = "concierge_session"
# What Studio sends as its bearer once the session lives in the httpOnly cookie. Studio shares an
# origin with the marketing pages and their third-party scripts (moved 2026-12-04), so the session
# itself is kept where no script can read it; the browser attaches it, SameSite=Strict.
COOKIE_BEARER = "cookie"


def session_token(authorization: str, cookie: str) -> str:
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token and token != COOKIE_BEARER:
        return token
    return cookie or ""


async def current_user(authorization: str = Header(default=""),
                       concierge_session: str = Cookie(default=""), request: Request = None) -> dict:
    token = session_token(authorization, concierge_session)
    if not token or len(token) > 256:
        raise HTTPException(401, "Bearer authentication required")
    row = await db.pool().fetchrow(
        "SELECT u.id,u.tenant_id,u.email,u.role,t.slug,t.name "
        "FROM tenant_sessions s JOIN tenant_users u ON u.id=s.user_id "
        "JOIN tenants t ON t.id=u.tenant_id "
        "WHERE s.token_hash=$1 AND s.expires_at>now() AND u.active "
        "AND (s.delegated_by IS NULL OR EXISTS (SELECT 1 FROM tenant_users boss WHERE boss.id=s.delegated_by "
        "AND boss.active AND licence_access(boss.tenant_id)))",
        digest(token),
    )
    if not row:
        raise HTTPException(401, "Session expired or invalid")
    from . import licensing
    path = request.scope["path"].rstrip("/") if request else ""
    if path not in licensing.EXEMPT:
        await licensing.require(row["tenant_id"], licensing.feature(path))
    return dict(row)


def require_role(user: dict, role: str) -> None:
    if ROLES[user["role"]] < ROLES[role]:
        raise HTTPException(403, "Insufficient permissions")


async def logout(token: str) -> None:
    await db.pool().execute("DELETE FROM tenant_sessions WHERE token_hash=$1", digest(token))
