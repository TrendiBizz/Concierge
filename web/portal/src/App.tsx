import {lazy, Suspense, useEffect, useMemo, useRef, useState} from 'react';
import NumberFlow from '@number-flow/react';
import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import '@astryxdesign/theme-neutral/theme.css';
import {Theme, defineTheme} from '@astryxdesign/core/theme';
import {neutralTheme} from '@astryxdesign/theme-neutral/built';
import {Button} from '@astryxdesign/core/Button';
import {HStack} from '@astryxdesign/core/HStack';
import {Card} from '@astryxdesign/core/Card';
import {Heading} from '@astryxdesign/core/Heading';
import {TextInput} from '@astryxdesign/core/TextInput';
import {CheckboxInput} from '@astryxdesign/core/CheckboxInput';
import {Section} from '@astryxdesign/core/Section';
import {Timestamp} from '@astryxdesign/core/Timestamp';
import {Table} from '@astryxdesign/core/Table';
import type {TableColumn} from '@astryxdesign/core/Table';
import {proportional} from '@astryxdesign/core/Table';
import {TextArea} from '@astryxdesign/core/TextArea';
import {FileInput} from '@astryxdesign/core/FileInput';
import {Banner} from '@astryxdesign/core/Banner';
import {Badge} from '@astryxdesign/core/Badge';
import {TabList, Tab} from '@astryxdesign/core/TabList';
import {NotifyProvider, useNotify} from './Notify';
import {CmdK} from './CmdK';
const Companies = lazy(() => import('./Companies').then((m) => ({default: m.Companies})));
const SavedReplies = lazy(() => import('./SavedReplies').then((m) => ({default: m.SavedReplies})));
const Knowledge = lazy(() => import('./Knowledge').then((m) => ({default: m.Knowledge})));
const Privacy = lazy(() => import('./Privacy').then((m) => ({default: m.Privacy})));
const Billing = lazy(() => import('./Billing').then((m) => ({default: m.Billing})));
const Invoices = lazy(() => import('./Invoices').then((m) => ({default: m.Invoices})));
const Integrations = lazy(() => import('./Integrations').then((m) => ({default: m.Integrations})));
const OnboardingHub = lazy(() => import('./OnboardingHub').then((m) => ({default: m.OnboardingHub})));
const SetupAssistant = lazy(() => import('./SetupAssistant').then((m) => ({default: m.SetupAssistant})));
const FirstRunTour = lazy(() => import('./FirstRunTour').then((m) => ({default: m.FirstRunTour})));
const TabGuideDrawer = lazy(() => import('./TabGuideDrawer').then((m) => ({default: m.TabGuideDrawer})));
import {celebrateOnce} from './celebrate';
import {Icon} from './icons';
import {createApi, isGenericFailure} from './api';
import './shell.css';
import {copyText} from './clipboard';
import {PhoneForwarding} from './PhoneForwarding';
import {InternationalizationProvider} from '@astryxdesign/core/i18n';
import {StatusLine} from './StatusLine';
import {QrCode, qrDownloadHref} from './QrCode';
import {installAvailable, installUrl, isInstalled, onInstallChange, promptInstall} from './installPrompt';
import en from './locales/en.json';
const navLoaders = import.meta.glob<{default: Record<string, string>}>('./i18n/nav/*.json');
const copyLoaders = import.meta.glob<{default: Record<string, string>}>('./i18n/copy/*.json');

const localeLoaders = import.meta.glob<{default: Record<string, string>}>(['./locales/*.json', '!./locales/en.json']);


import {VersionLabel} from './OwnerDesk';
const Home = lazy(() => import('./Home'));
const Texts = lazy(() => import('./Texts'));
const PermissionsPage = lazy(() => import('./Permissions'));
const ProductsPage = lazy(() => import('./Products'));
const Crm = lazy(() => import('./CrmQuotes').then((m) => ({default: m.Crm})));
const Quotes = lazy(() => import('./CrmQuotes').then((m) => ({default: m.Quotes})));
const Contacts = lazy(() => import('./CrmQuotes').then((m) => ({default: m.Contacts})));
const Pipeline = lazy(() => import('./Pipeline').then((m) => ({default: m.Pipeline})));
const Media = lazy(() => import('./Engage').then((m) => ({default: m.Media})));
const Social = lazy(() => import('./Engage').then((m) => ({default: m.Social})));

type Brand = {name: string; accent: string; contact: string; logo?: string | null};
const CATALOGS: Record<string, Record<string, string>> = {en};
const LOCALES: Array<[string, string]> = [
  ['en', 'English'], ['af-ZA', 'Afrikaans'], ['ar-SA', 'العربية'], ['ca-ES', 'Català'],
  ['cs-CZ', 'Čeština'], ['da-DK', 'Dansk'], ['de-DE', 'Deutsch'], ['el-GR', 'Ελληνικά'],
  ['es-ES', 'Español'], ['fi-FI', 'Suomi'], ['fr-FR', 'Français'], ['he-IL', 'עברית'],
  ['hu-HU', 'Magyar'], ['it-IT', 'Italiano'], ['ja-JP', '日本語'], ['ko-KR', '한국어'],
  ['nl-NL', 'Nederlands'], ['no-NO', 'Norsk'], ['pl-PL', 'Polski'], ['pt-BR', 'Português (BR)'],
  ['pt-PT', 'Português (PT)'], ['ro-RO', 'Română'], ['ru-RU', 'Русский'], ['sr-SP', 'Српски'],
  ['sv-SE', 'Svenska'], ['tr-TR', 'Türkçe'], ['uk-UA', 'Українська'], ['vi-VN', 'Tiếng Việt'],
  ['zh-CN', '中文（简体）'], ['zh-TW', '中文（繁體）'],
];
// Only locales a human has actually reviewed are exposed to customers.
const REVIEWED = new Set(['en', 'af-ZA']);
const LOCALE_PREFIX = (value: string) => LOCALES.find(([code]) => code.toLowerCase().startsWith(value.toLowerCase().split('-')[0]))?.[0] || 'en';
const hasLocale = (code: string) => LOCALES.some(([item]) => item === code);

function initialLocale() {
  const query = new URLSearchParams(location.search).get('lang');
  if (query && hasLocale(LOCALE_PREFIX(query))) return LOCALE_PREFIX(query);
  const saved = localStorage.getItem('concierge.locale');
  if (saved && hasLocale(saved)) return saved;
  if (navigator.language) return LOCALE_PREFIX(navigator.language);
  return 'en';
}
type Asset = {id: string; kind: string; template: string; prompt: string; format: string; created_at: string; original_name?: string};
type Business = {name: string; site_url: string; notify_email: string; notify_phone: string; public_key: string};
type Post = {id: string; status: string; content: string; link?: string; hashtags?: string; last_error?: string; scheduled_at?: number | string; created_at?: string};
type Lead = {id: string; name?: string; email?: string; phone?: string; channel: string; status: string; created_at: string; message?: string};
type QuoteLine = {description: string; quantity: number; unit_price_cents: number; amount_cents?: number};
type Quote = {id: string; title: string; currency: string; status: string; lines: QuoteLine[]; subtotal_cents: number; tax_cents: number; total_cents: number; notes?: string; created_at: string; lead_id: string; version: number; public_token?: string; sent_at?: string};

function readRaw(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('Could not read ' + file.name));
    reader.readAsDataURL(file);
  });
}


function ErrorNote({message}: {message: string}) {
  const ref = useRef<HTMLParagraphElement>(null);
  // Bring the message into view: an error below the fold, or in a long form, is an error nobody sees.
  useEffect(() => { ref.current?.scrollIntoView({block: 'nearest', behavior: 'smooth'}); }, [message]);
  return (
    <p ref={ref} role="alert" className="error-note"><strong>Problem:</strong> {message}</p>
  );
}



/** Ask for a channel's permission where the owner actually uses it.
 *
 * Permissions used to be a page in the sidebar. An owner who has finished setup does not want a
 * console of eleven switches as a permanent menu item: they want to use Texts, Calls or Social and
 * be asked once, in place, when something is not allowed yet.
 */
function ChannelAsk({token, channels, question}: {token: string; channels: string[]; question: string}) {
  const api = useApi(token);
  const [state, setState] = useState<Record<string, {authorized?: boolean}>>({});
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  const load = () => api('/owner/onboarding/authorizations').then(setState).catch(() => undefined);
  useEffect(() => { void load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [token]);

  const missing = channels.filter((channel) => state[channel]?.authorized !== true);
  if (!missing.length) return null;

  async function allow() {
    setBusy(true); setProblem('');
    try {
      for (const channel of channels) {
        await api('/owner/onboarding/authorizations', 'POST', {channel, authorized: true, acknowledgement: true});
      }
      await load();
    } catch (error) {
      setProblem(error instanceof Error ? error.message : 'Could not save that');
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12}}>
        <div>
          <strong>Can Concierge {question}?</strong>
          <p style={{margin: '4px 0 0', fontSize: 14, opacity: 0.8}}>It stays off until you allow it, and you can withdraw it by asking us.</p>
        </div>
        <Button label={busy ? 'Saving…' : 'Allow'} variant="primary" onClick={allow} />
      </div>
      {problem ? <ErrorNote message={problem} /> : null}
    </Card>
  );
}

function useApi(token: string) {
  // One implementation, in api.ts: five page-local copies is how Cloudflare's error page once
  // got printed at a customer.
  return createApi(token);
}


function TranslationNote({locale}: {locale: string}) {
  if (REVIEWED.has(locale)) return null;
  const label = LOCALES.find(([code]) => code === locale)?.[1] || locale;
  return (
    <Banner
      status="warning"
      title={label + ' translation'}
      description={<>Automated and not reviewed by a native speaker. We welcome corrections — <a href={'mailto:admin@trendibizz.com?subject=' + encodeURIComponent('Translation feedback: ' + locale)}>tell us what to improve</a>.</>}
      isDismissable
    />
  );
}

/** The greeting should match the clock, not the time I wrote the string. */
function greeting(): string {
  const hour = Number(new Intl.DateTimeFormat('en-NZ', {hour: 'numeric', hour12: false, timeZone: 'Pacific/Auckland'}).format(new Date()));
  if (hour < 12) return 'good morning';
  if (hour < 17) return 'good afternoon';
  return 'good evening';
}

function RequestLink({title, intro, note, onToken}: {title: string; intro: string; note?: string; onToken?: (token: string) => void}) {
  const api = useApi('');
  // Remember the address on this device so the next sign-in is one tap, not retyping.
  const [email, setEmailState] = useState(() => { try { return localStorage.getItem('concierge:last-email') || ''; } catch { return ''; } });
  const setEmail = (v: string) => { setEmailState(v); try { localStorage.setItem('concierge:last-email', v.trim()); } catch { /* storage blocked */ } };
  const [sent, setSent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  // An installed app has its own storage and the emailed link opens in Safari, so a link cannot
  // sign somebody in *here*. A six-digit code can be typed where they already are; that is the
  // default when we can tell we are installed.
  const installed = isInstalled();
  const [mode, setMode] = useState<'code' | 'link'>(installed ? 'code' : 'link');
  const [codeSent, setCodeSent] = useState(false);
  const [code, setCode] = useState('');
  const [codeBusy, setCodeBusy] = useState(false);

  async function submit() {
    if (!email.trim()) { setError('Enter the email address your invite came to.'); return; }
    setBusy(true); setError('');
    try {
      await api('/owner/auth/link', 'POST', {email: email.trim()});
      setSent(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not send the link');
    }
    setBusy(false);
  }

  async function sendCode() {
    if (!email.trim()) { setError('Enter the email address your invite came to.'); return; }
    setCodeBusy(true); setError('');
    try {
      await api('/owner/auth/code', 'POST', {email: email.trim()});
      setCodeSent(true);
    } catch (e) {
      // describeFailure hides 5xx detail, leaving a generic sentence; say what actually happened.
      const message = e instanceof Error ? e.message : '';
      setError(!message || isGenericFailure(message)
        ? 'The sign-in code could not be sent. Please try again.' : message);
    }
    setCodeBusy(false);
  }

  async function verifyCode(typed?: string) {
    const entered = (typed ?? code).trim();
    if (!/^\d{6}$/.test(entered)) { setError('Enter the six digits from the email.'); return; }
    setCodeBusy(true); setError('');
    try {
      const data = await api('/owner/auth/code/verify', 'POST', {email: email.trim(), code: entered}) as {access_token: string};
      onToken?.(data.access_token);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'That code did not work.');
    }
    setCodeBusy(false);
  }

  return (
    <div style={{maxWidth: 460, margin: '10vh auto', padding: 24}}>
      <Heading level={1}>{title}</Heading>
      <p>{intro}</p>
      {note ? <p>{note}</p> : null}

      {mode === 'code' ? (
        <Card>
          <Heading level={2}>{codeSent ? 'Enter the six-digit code' : 'Sign in with a code'}</Heading>
          {codeSent ? (
            <>
              <p>We emailed a six-digit code to <strong>{email.trim()}</strong>. It works once and expires in 10 minutes.</p>
              <TextInput label="Six-digit code" value={code} autoComplete="one-time-code" inputMode="numeric" hasAutoFocus
                onChange={(v) => { const digits = v.replace(/\D/g, '').slice(0, 6); setCode(digits); if (digits.length === 6 && !codeBusy) void verifyCode(digits); }} />
              <div style={{marginTop: 16}}>
                <Button label={codeBusy ? 'Signing in…' : 'Sign in'} variant="primary" isDisabled={codeBusy} onClick={() => void verifyCode()} />
                <Button label="Send a new code" variant="ghost" onClick={() => void sendCode()} />
              </div>
            </>
          ) : (
            <>
              <p>A code is typed here, so it works in the installed app as well as in a browser.</p>
              <TextInput label="Email" type="email" value={email} onChange={setEmail} autoComplete="email" hasAutoFocus={!email}
                onEnter={() => void sendCode()} />
              <div style={{marginTop: 16}}>
                <Button label={codeBusy ? 'Sending…' : 'Email me a code'} variant="primary" isDisabled={codeBusy} onClick={() => void sendCode()} />
              </div>
            </>
          )}
          <p style={{fontSize: 13, opacity: 0.75}}>
            <Button label="Use a sign-in link instead" variant="ghost" onClick={() => { setMode('link'); setSent(false); }} />
          </p>
        </Card>
      ) : sent ? (
        <Card>
          <Heading level={2}>Check your email</Heading>
          <p>If {email.trim()} has an account, a one-click link is on its way. It works once and expires in 24 hours.</p>
          <p>Nothing arrived? Check the spam folder, then try again.</p>
          <Button label="Send it again" variant="secondary" onClick={() => { setSent(false); }} />
        </Card>
      ) : (
        <Card>
          <TextInput label="Email" type="email" value={email} onChange={setEmail} />
          <div style={{marginTop: 16}}>
            <Button label={busy ? 'Sending…' : 'Email me a sign-in link'} variant="primary" onClick={submit} />
            <Button label="Use a six-digit code instead" variant="ghost" onClick={() => { setMode('code'); setCodeSent(false); }} />
          </div>
          <p style={{fontSize: 13, opacity: 0.75}}>No password to remember: the link signs you in.</p>
        </Card>
      )}
      {error ? <ErrorNote message={error} /> : null}
    </div>
  );
}

function Login({locale, setLocale, tr, onToken}: {locale: string; setLocale: (v: string) => void; tr: (key: string) => string; onToken: (token: string) => void}) {
  return (
    <div>
      <div style={{display: 'flex', justifyContent: 'flex-end', padding: '16px 24px 0'}}>
        <select aria-label={tr('Language')} value={locale} onChange={(e) => setLocale(e.target.value)} style={{padding: 8, borderRadius: 8, border: '1px solid var(--color-border)'}}>
          {LOCALES.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
        </select>
      </div>
      <RequestLink
        title="Concierge"
        intro="Sign in to set up your business, generate marketing media and manage enquiries."
        onToken={onToken}
      />
      <div style={{maxWidth: 460, margin: '-6vh auto 0', padding: '0 24px 48px'}}>
        <TranslationNote locale={locale} />
      </div>
    </div>
  );
}

// A token is redeemed once per page load, whatever React does with effects.
const redeemInFlight = new Set<string>()

function hasStoredSession(): boolean {
  try { return Boolean(localStorage.getItem('concierge.token')); } catch { return false; }
}

function Invite({onToken}: {onToken: (token: string) => void}) {
  const token = location.hash.startsWith('#invite=') ? location.hash.slice(8) : '';
  const api = useApi('');
  const [failed, setFailed] = useState(!token);
  const [problem, setProblem] = useState('');
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!token) { setFailed(true); return; }
    if (redeemInFlight.has(token)) return;
    redeemInFlight.add(token);
    let cancelled = false;
    api('/owner/auth/invite', 'POST', {token})
      .then((data) => {
        if (cancelled) return;
        // The link is spent: drop it from the address bar so a refresh cannot replay it.
        history.replaceState(null, '', location.pathname + location.search);
        onToken(data.access_token);
      })
      .catch((e) => {
        redeemInFlight.delete(token);
        if (cancelled) return;
        setFailed(true);
        setProblem(e instanceof Error ? e.message : 'This link has expired.');
      });
    return () => { cancelled = true; };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, attempt]);

  if (!failed) {
    return (
      <div style={{maxWidth: 460, margin: '10vh auto', padding: 24, textAlign: 'center'}}>
        <Heading level={1}>Welcome to Concierge</Heading>
        <p>Signing you in…</p>
      </div>
    );
  }
  return (
    <div>
      <RequestLink
        title="Welcome to Concierge"
        intro="This link has expired or has already been used."
        note="Enter your email and we will send you a fresh one-click link. No password needed."
        onToken={(t) => {
          history.replaceState(null, '', location.pathname + location.search);
          onToken(t);
        }}
      />
      {problem ? <div style={{maxWidth: 460, margin: '0 auto', padding: '0 24px 48px'}}><ErrorNote message={problem} /></div> : null}
      <div style={{maxWidth: 460, margin: '0 auto', padding: '0 24px 48px'}}>
        <Button label="Try this link again" variant="ghost" onClick={() => { setFailed(false); setProblem(''); setAttempt(attempt + 1); }} />
        {hasStoredSession() ? (
          <Button label="Go back to the account signed in on this browser" variant="ghost"
                  onClick={() => { history.replaceState(null, '', '/studio/'); location.reload(); }} />
        ) : null}
      </div>
    </div>
  );
}

type Capability = {
  key: string;
  channels: string[];
  title: string;
  what: string;
  data: string;
  undo: string;
};

// One card per thing a customer might want switched on, in their words. Each card says what we
// will do, what data it touches, and how to undo it, and the customer's own click is what grants
// it — the same rule the Permissions tab follows, just without making them hunt for that tab.
const CAPABILITIES: Capability[] = [
  {key: 'email', channels: ['email_read', 'email_send'], title: 'Read and reply to my email',
   what: 'Concierge reads enquiries sent to your business address and drafts the replies for you to approve.',
   data: 'The text of emails sent to your business address.',
   undo: 'Withdraw it here at any time. Nothing is deleted.'},
  {key: 'phone', channels: ['telephone'], title: 'Answer my phone',
   what: 'Concierge answers calls on the number you point at Trendi and takes a message.',
   data: 'What the caller says, and any number they give.',
   undo: 'Withdraw it and calls stop being answered at once.'},
  {key: 'recording', channels: ['call_recording'], title: 'Record calls',
   what: 'Callers hear "Our calls are recorded for quality and training purposes" before recording starts, and recording stops if they object.',
   data: 'The audio of the call and its transcript.',
   undo: 'Withdraw it and new calls are not recorded.'},
  {key: 'texts', channels: ['sms_read', 'sms_send'], title: 'Text customers',
   what: 'Concierge reads texts sent to your business number and can reply and send reminders.',
   data: 'Texts to and from your business number.',
   undo: 'Withdraw it at once.'},
  {key: 'social', channels: ['social'], title: 'Post to my social accounts',
   what: 'Drafts are published only after you approve each one.',
   data: 'The posts you approve.',
   undo: 'Withdraw it at once.'},
];

function Capabilities({token, onChanged}: {token: string; onChanged?: () => void}) {
  const api = useApi(token);
  const [auth, setAuth] = useState<Record<string, {authorized?: boolean}>>({});
  const [busy, setBusy] = useState('');
  const [note, setNote] = useState('');
  const [problem, setProblem] = useState('');

  const load = () => api('/owner/onboarding/authorizations').then(setAuth).catch(() => undefined);
  useEffect(() => { void load(); }, [token]);

  const on = (cap: Capability) => cap.channels.every((channel) => auth[channel]?.authorized === true);
  const allowed = CAPABILITIES.filter(on).length;

  async function decide(cap: Capability, allow: boolean) {
    setBusy(cap.key); setProblem(''); setNote('');
    try {
      for (const channel of cap.channels) {
        await api('/owner/onboarding/authorizations', 'POST',
                  {channel, authorized: allow, acknowledgement: true});
      }
      await load();
      setNote(allow ? 'Allowed: ' + cap.title + '.' : 'Withdrawn: ' + cap.title + '.');
      onChanged?.();
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'Could not save that permission');
    }
    setBusy('');
  }

  return (
    <div style={{marginTop: 24}}>
      <Heading level={3}>What should Concierge do for you?</Heading>
      <p>We can only do what you allow. {allowed} of {CAPABILITIES.length} are switched on.</p>
      {CAPABILITIES.map((cap) => {
        const granted = on(cap);
        return (
          <div key={cap.key} style={{border: '1px solid var(--color-border)', borderRadius: 10, padding: 14, marginBottom: 10, background: granted ? 'rgba(34,197,94,0.08)' : 'transparent'}}>
            <div style={{display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12}}>
              <strong>{cap.title}</strong>
              <span style={{fontSize: 13, opacity: 0.8}}>{granted ? 'Switched on' : 'Not allowed'}</span>
            </div>
            <p style={{margin: '6px 0 2px', fontSize: 14}}>{cap.what}</p>
            <p style={{margin: 0, fontSize: 13, opacity: 0.75}}>It uses: {cap.data} {cap.undo}</p>
            <div style={{marginTop: 8}}>
              <Button
                label={busy === cap.key ? 'Saving…' : granted ? 'Withdraw this' : 'Yes, allow this'}
                variant={granted ? 'ghost' : 'primary'}
                onClick={() => decide(cap, !granted)}
              />
            </div>
          </div>
        );
      })}
      {note ? <p role="status" style={{fontSize: 14}}>{note}</p> : null}
      {problem ? <ErrorNote message={problem} /> : null}
      <p style={{fontSize: 13, opacity: 0.75}}>
        You can change any of these later in the Permissions tab. Withdrawing takes effect immediately.
      </p>
    </div>
  );
}

/**
 * "Pause everything" — one switch the owner can always see.
 *
 * It stops Concierge answering and sending for this business only. Pausing is confirmed first,
 * because an accidental pause means customers stop getting answers, and the strip then stays on
 * screen with the date it started until it is turned back on.
 */

function Team({token}: {token: string}) {
  const api = useApi(token);
  const [data, setData] = useState<{members: {id: string; email: string; role: string; active: boolean}[]; invitations: {email: string; role: string; expires_at: string}[]; you: string} | null>(null);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('viewer');
  const [link, setLink] = useState('');
  const [problem, setProblem] = useState('');
  const [status, setStatus] = useState('');

  async function load() {
    try { setData(await api('/owner/team') as typeof data); }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Could not load your team'); }
  }
  useEffect(() => { load(); }, [token]);

  async function invite() {
    setProblem(''); setStatus(''); setLink('');
    if (!email.trim()) { setProblem('Enter the email address to invite.'); return; }
    try {
      const answer = await api('/owner/invitations', 'POST', {email: email.trim(), role}) as {invitation_url: string};
      setLink(answer.invitation_url);
      setStatus('Invitation ready. Send this link to ' + email.trim() + ' — it works once, for 24 hours, and needs no password.');
      setEmail('');
      await load();
    } catch (e) { setProblem(e instanceof Error ? e.message : 'Could not create that invitation'); }
  }

  async function setRoleFor(id: string, next: string) {
    setProblem('');
    try { await api('/owner/team/' + id, 'PATCH', {role: next}); setStatus('Role updated.'); await load(); }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Could not change that role'); }
  }

  async function setActive(id: string, active: boolean) {
    setProblem('');
    try {
      await api('/owner/team/' + id + (active ? '/reactivate' : '/deactivate'), 'POST');
      setStatus(active ? 'Access restored.' : 'Access removed. They are signed out now.');
      await load();
    } catch (e) { setProblem(e instanceof Error ? e.message : 'Could not change that person\'s access'); }
  }

  return (
    <div style={{maxWidth: 900}}>
      <p>Everyone who can sign in to this workspace, and what they are allowed to do. Viewers can look, editors can change things, owners can also manage people and permissions.</p>
      <Card>
        <Heading level={2}>People</Heading>
        {data?.members.length ? data.members.map((member) => (
          <div key={member.id} style={{display: 'flex', gap: 12, alignItems: 'center', borderBottom: '1px solid var(--color-border)', padding: '10px 0', flexWrap: 'wrap'}}>
            <strong style={{flex: 1, minWidth: 200}}>{member.email}{member.id === data.you ? ' (you)' : ''}</strong>
            <select value={member.role} onChange={(e) => setRoleFor(member.id, e.target.value)} disabled={member.id === data.you} aria-label={'Role for ' + member.email} style={{padding: 6}}>
              <option value="viewer">viewer</option>
              <option value="editor">editor</option>
              <option value="owner">owner</option>
            </select>
            {member.active
              ? <Button label="Remove access" variant="secondary" onClick={() => setActive(member.id, false)} />
              : <><Badge label="no access" variant="warning" /><Button label="Restore access" variant="secondary" onClick={() => setActive(member.id, true)} /></>}
          </div>
        )) : <p>No people loaded yet.</p>}
      </Card>

      <Card>
        <Heading level={2}>Invite someone</Heading>
        <TextInput label="Their email address" value={email} onChange={setEmail} />
        <label style={{display: 'block', margin: '8px 0'}}>
          What they can do
          <select value={role} onChange={(e) => setRole(e.target.value)} style={{display: 'block', padding: 8, width: '100%'}}>
            <option value="viewer">viewer — can look, cannot change anything</option>
            <option value="editor">editor — can reply, quote and book</option>
            <option value="owner">owner — can also manage people and permissions</option>
          </select>
        </label>
        <Button label="Create invitation" variant="primary" onClick={invite} />
        {link ? (
          <div style={{display: 'flex', gap: 18, alignItems: 'flex-start', flexWrap: 'wrap', marginTop: 12}}>
            <div style={{flex: '0 1 200px'}}>
              <QrCode value={link} size={180} label="QR code for this invitation" />
              <p style={{fontSize: 13, margin: '8px 0 0'}}>Scan with a phone camera to open the invitation on the phone. After signing in, tap <strong>Install app</strong> to keep Concierge on the home screen.</p>
              <a download="concierge-invitation-qr.svg" href={qrDownloadHref(link)} style={{fontSize: 13}}>Download the QR to print</a>
            </div>
            <div style={{flex: '1 1 280px', minWidth: 220}}>
              <p role="status" style={{marginTop: 0}}><strong>Send them this:</strong> <a href={link}>{link}</a></p>
              <p style={{fontSize: 13, opacity: 0.75}}>The link works once, for 24 hours, and needs no password.</p>
            </div>
          </div>
        ) : null}
        {data?.invitations.length ? (
          <>
            <Heading level={2}>Invited, not arrived</Heading>
            {data.invitations.map((i) => <p key={i.email}>{i.email} · {i.role} · expires {new Date(i.expires_at).toLocaleString()}</p>)}
          </>
        ) : null}
      </Card>
      {problem ? <ErrorNote message={problem} /> : null}
      {<StatusLine text={status} />}
    </div>
  );
}

function YourCrm({token}: {token: string}) {
  const api = useApi(token);
  const [hook, setHook] = useState<{url: string; active: boolean} | null>(null);
  const [url, setUrl] = useState('');
  const [secret, setSecret] = useState('');
  const [csvText, setCsvText] = useState('');
  const [result, setResult] = useState('');
  const [problem, setProblem] = useState('');

  async function load() {
    try { const answer = await api('/owner/webhooks') as {webhook: {url: string; active: boolean} | null}; setHook(answer.webhook); setUrl(answer.webhook?.url || ''); }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Could not load your CRM settings'); }
  }
  useEffect(() => { load(); }, [token]);

  async function saveHook() {
    setProblem(''); setResult('');
    try { await api('/owner/webhooks', 'POST', {url: url.trim(), secret: secret.trim()}); setSecret(''); setResult('Saved. New customers will be sent there.'); await load(); }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Could not save that address'); }
  }
  async function removeHook() {
    setProblem(''); setResult('');
    try { await api('/owner/webhooks', 'DELETE'); setResult('Removed. Nothing will be sent.'); await load(); }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Could not remove that'); }
  }
  async function sendNow() {
    setProblem(''); setResult('');
    try { const answer = await api('/owner/webhooks/deliver', 'POST') as {sent: number; failed: number}; setResult('Sent ' + answer.sent + ', failed ' + answer.failed + '.'); }
    catch (e) { setProblem(e instanceof Error ? e.message : 'Could not deliver'); }
  }
  async function importCsv() {
    setProblem(''); setResult('');
    try {
      const answer = await api('/owner/import/contacts', 'POST', {format: 'csv', data: csvText}) as {contacts: number; addresses: number; skipped: unknown[]};
      setResult('Imported ' + answer.contacts + ' people, ' + answer.addresses + ' addresses, skipped ' + answer.skipped.length + '.');
      setCsvText('');
    } catch (e) { setProblem(e instanceof Error ? e.message : 'Could not import that file'); }
  }
  async function download(format: 'json' | 'csv') {
    // Not a plain navigation. Auth is a bearer token held in memory, not a cookie, so clicking a
    // bare link sends no credentials and the export answers 401 -- which is exactly what the first
    // browser test caught. Fetch it with the header, then hand the bytes to the browser.
    setProblem(''); setResult('');
    try {
      const response = await fetch('/owner/export/contacts?format=' + format, {
        headers: {Authorization: 'Bearer ' + token}, cache: 'no-store',
      });
      if (!response.ok) throw new Error('The export was refused (' + response.status + ').');
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = 'customers.' + format;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setResult('Downloaded your customer list as ' + format.toUpperCase() + '.');
    } catch (e) { setProblem(e instanceof Error ? e.message : 'Could not download your data'); }
  }

  return (
    <div style={{maxWidth: 900}}>
      <p>Keep your customer list where you want it. Nothing here is locked in: take it out whenever you like, or have new customers pushed straight into the system you already use.</p>
      <Card>
        <Heading level={2}>Take your data with you</Heading>
        <p>Every customer, with every phone number and email address they can be reached at.</p>
        <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
          <Button label="Download as CSV" variant="secondary" onClick={() => download('csv')} />
          <Button label="Download as JSON" variant="secondary" onClick={() => download('json')} />
        </div>
      </Card>

      <Card>
        <Heading level={2}>Bring your existing customers in</Heading>
        <p>Paste a CSV with columns for name, phone and email — the same shape most systems export. Running it twice is safe: people you already have are matched on their phone or email, not duplicated.</p>
        <TextArea label="Paste your CSV here" value={csvText} onChange={setCsvText} rows={6} />
        <Button label="Import" variant="primary" onClick={importCsv} />
      </Card>

      <Card>
        <Heading level={2}>Send new customers to your CRM</Heading>
        <p>We will POST each new customer to your address, signed with a shared secret so your side can prove it came from us.</p>
        <TextInput label="Your endpoint (https)" value={url} onChange={setUrl} />
        <TextInput label="Shared secret (16+ characters)" value={secret} onChange={setSecret} />
        <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
          <Button label="Save" variant="primary" onClick={saveHook} />
          {hook ? <Button label="Send queued now" variant="secondary" onClick={sendNow} /> : null}
          {hook ? <Button label="Remove" variant="ghost" onClick={removeHook} /> : null}
        </div>
        {hook ? <StatusLine text={'Connected to ' + hook.url + '.'} /> : <p>Sending is off until you add an address.</p>}
      </Card>
      {problem ? <ErrorNote message={problem} /> : null}
      {<StatusLine text={result} />}
    </div>
  );
}

function PauseStrip({token}: {token: string}) {
  const api = useApi(token);
  const [state, setState] = useState<{paused: boolean; since: string | null} | null>(null);
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState('');

  useEffect(() => {
    api('/owner/pause').then(setState).catch(() => setState(null));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  if (!state) return null;

  async function toggle(paused: boolean) {
    setBusy(true); setProblem('');
    try {
      setState(await api('/owner/pause', 'POST', {paused}));
      setConfirming(false);
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'Could not change that');
    }
    setBusy(false);
  }

  if (state.paused) {
    return (
      <Card>
        <div style={{display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap'}}>
          <strong>Concierge is paused.</strong>
          <span>
            Nobody is being answered and nothing is being sent
            {state.since ? ' since ' + new Date(state.since).toLocaleString() : ''}. Messages
            are still being saved, so you are not losing anyone.
          </span>
          <Button label={busy ? 'Starting…' : 'Start answering again'} variant="primary"
                  onClick={() => toggle(false)} />
        </div>
        {problem ? <ErrorNote message={problem} /> : null}
      </Card>
    );
  }

  return (
    <Card>
      <div style={{display: 'flex', gap: 12, alignItems: 'center', flexWrap: 'wrap'}}>
        <strong>Pause everything</strong>
        <span>Stops Concierge answering customers and sending anything, for your business only. Messages still get saved.</span>
        {confirming ? (
          <>
            <strong>Pause now?</strong>
            <Button label={busy ? 'Pausing…' : 'Yes, pause'} variant="primary" onClick={() => toggle(true)} />
            <Button label="Cancel" variant="ghost" onClick={() => setConfirming(false)} />
          </>
        ) : (
          <Button label="Pause now" variant="secondary" onClick={() => setConfirming(true)} />
        )}
      </div>
      {problem ? <ErrorNote message={problem} /> : null}
    </Card>
  );
}

type Suggestion = {
  website: string;
  name: string;
  logo: {data: string; bytes: number; rendered_from_svg: boolean; text_font_risk?: boolean; font_substituted?: boolean; note?: string} | null;
  logo_alternatives: Array<{source?: string; data?: string; why?: string; text_font_risk?: boolean; font_substituted?: boolean; note?: string}>;
  accent: string;
  accent_source: string;
  contact: {phone: string; email: string; line: string};
  socials: Record<string, string>;
  platform: {kind: string; generator: string; elementor: boolean; install_hint: string};
  timezone: string;
  country_code: string;
  notes: string[];
};

// Offered first, never a hex box: the customer picks a colour, they do not type one.
const ACCENT_PRESETS = ['#7142d6', '#c8f560', '#0ea5e9', '#10b981', '#f59e0b', '#ef4444', '#111827', '#db2777'];
const TIMEZONES: Array<[string, string]> = [
  ['Pacific/Auckland', 'New Zealand (Auckland)'],
  ['Australia/Sydney', 'Australia (Sydney)'],
  ['Europe/London', 'United Kingdom (London)'],
  ['America/New_York', 'United States (Eastern)'],
  ['America/Chicago', 'United States (Central)'],
  ['America/Los_Angeles', 'United States (Pacific)'],
  ['Asia/Singapore', 'Singapore'],
  ['UTC', 'UTC'],
];

// The install QR for someone who is signed in. It carries a one-hour sign-in ticket, so the app that
// lands on the phone opens already signed in — a QR that ends at a sign-in box is no QR at all.
// The ticket is renewed before it lapses; the public install page has no ticket and is the fallback.
function PhoneInstall({token}: {token: string}) {
  const api = useApi(token);
  const notify = useNotify();
  const [url, setUrl] = useState('');
  useEffect(() => {
    let live = true;
    const mint = () => api('/owner/auth/install-ticket', 'POST', {})
      .then((data) => { if (live && data?.url) setUrl(String(data.url)); })
      .catch(() => { if (live) setUrl(''); });
    void mint();
    const timer = window.setInterval(() => { void mint(); }, 50 * 60 * 1000);
    return () => { live = false; window.clearInterval(timer); };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);
  const link = url || installUrl();
  return (
    <div style={{marginTop: 20, padding: 16, border: '1px solid var(--line, #333)', borderRadius: 10}}>
      <Heading level={3}>Put Concierge on your phone</Heading>
      <p style={{fontSize: 14}}>
        Scan with your phone. Android: tap <strong>Install</strong>. iPhone: the page shows five short steps
        (download the icon, then Settings → Profile Downloaded → Install). Open the new icon and you are already signed in.
      </p>
      <div style={{display: 'flex', gap: 16, alignItems: 'flex-start', flexWrap: 'wrap'}}>
        <QrCode value={link} size={180} label="QR code to install Concierge and sign in" />
        <div style={{fontSize: 14, maxWidth: 360}}>
          <p style={{marginTop: 0, fontSize: 13, opacity: 0.8}}>
            {url
              ? 'This code signs in whoever scans it, for one hour. Do not post or print it — it renews itself while this page is open.'
              : 'Could not make a sign-in code just now, so this code opens the install page only; you will sign in once on the phone.'}
          </p>
          <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
            <Button label="Send me the link" variant="secondary" onClick={() => { void copyText(link).then((ok: boolean) => notify(ok ? 'Link copied.' : 'This browser blocked the clipboard — select the link and copy it.')); }} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function LegacySetup({token, brand, setBrand, onDone}: {token: string; brand: Brand; setBrand: (b: Brand) => void; onDone: () => void}) {
  const api = useApi(token);
  const notify = useNotify();
  const [step, setStep] = useState(1);
  const [business, setBusiness] = useState<Business>({name: '', site_url: '', notify_email: '', notify_phone: '', public_key: ''});
  const [slug, setSlug] = useState('');
  const [status, setStatus] = useState('');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const [logo, setLogo] = useState<File | null>(null);
  // The review screen: one page of what we read, everything editable, one confirmation.
  const [website, setWebsite] = useState('');
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [reading, setReading] = useState(false);
  const [name, setName] = useState('');
  const [accent, setAccent] = useState('#c8f560');
  const [contact, setContact] = useState('');
  const [timezone, setTimezone] = useState('Pacific/Auckland');
  const [logoData, setLogoData] = useState<string | null>(null);
  const [install, setInstall] = useState<{found: boolean; detail: string} | null>(null);
  const [checkingSite, setCheckingSite] = useState(false);
  const [helpName, setHelpName] = useState('');
  const [helpPhone, setHelpPhone] = useState('');
  const [helpPlatform, setHelpPlatform] = useState('unsure');
  const [helpSite, setHelpSite] = useState('');
  const [helpSent, setHelpSent] = useState(false);
  const [helpBusy, setHelpBusy] = useState(false);

  useEffect(() => {
    api('/owner/onboarding').then((data) => {
      const b = data.business || {};
      setBusiness({name: b.name || '', site_url: b.site_url || '', notify_email: b.notify_email || '', notify_phone: b.notify_phone || '', public_key: b.public_key || ''});
      setSlug(b.slug || '');
      setWebsite(b.site_url || '');
      setName(b.name || '');
      setTimezone(b.timezone || 'Pacific/Auckland');
      setAccent(brand.accent || '#c8f560');
      setContact(brand.contact || '');
    }).catch((e) => setProblem(e instanceof Error ? e.message : 'Could not load setup'));
  }, [token]);

  async function readWebsite() {
    const address = website.trim();
    if (!address) { setProblem('Enter your website address first, for example yourbusiness.co.nz'); return; }
    setReading(true); setProblem(''); setStatus('Reading your public pages. This takes a few seconds.');
    try {
      const found: Suggestion = await api('/owner/onboarding/brand-suggestion?website=' + encodeURIComponent(address));
      setSuggestion(found);
      setName(found.name || business.name || '');
      setAccent(found.accent || '#c8f560');
      setContact(found.contact?.line || '');
      setTimezone(found.timezone || timezone);
      setLogoData(found.logo?.data || null);
      setStatus(found.logo ? '' : 'We could not find a logo you can use. You can upload one below.');
    } catch (e) {
      setProblem(e instanceof Error ? e.message : 'Could not read that website');
      setStatus('');
    }
    setReading(false);
  }

  async function saveEverything() {
    const chosen = name.trim();
    if (!chosen) { setProblem('Enter your business name.'); return; }
    setBusy(true); setProblem('');
    try {
      const fields: Record<string, unknown> = {name: chosen, site_url: website.trim() || null, timezone};
      const email = suggestion?.contact?.email || '';
      const phone = suggestion?.contact?.phone || '';
      if (email) fields.notify_email = email;
      if (phone) fields.notify_phone = phone;
      await api('/owner/onboarding/profile', 'PATCH', fields);
      const finalLogo = logoData || (logo ? await readRaw(logo) : null);
      const saved = await api('/owner/media/brand', 'PUT', {name: chosen, accent, contact: contact.trim(), ...(finalLogo ? {logo: finalLogo} : {})});
      setBrand({name: saved.name || chosen, accent: saved.accent || accent, contact: saved.contact || contact, logo: saved.logo_data || finalLogo});
      setBusiness({...business, name: chosen, site_url: website.trim(), notify_email: email || business.notify_email, notify_phone: phone || business.notify_phone});
      setStatus('Saved. This is how your business will appear.'); notify('Business saved.');
      setStep(3);
    } catch (e) { setProblem(e instanceof Error ? e.message : 'Save failed'); }
    setBusy(false);
  }

  async function checkLiveSite() {
    setCheckingSite(true); setProblem('');
    try {
      setInstall(await api('/owner/onboarding/install-check?website=' + encodeURIComponent(website.trim())));
    } catch (e) { setProblem(e instanceof Error ? e.message : 'Could not read your website'); }
    setCheckingSite(false);
  }

  const alternatives = (suggestion?.logo_alternatives || []).filter((item) => item.data);
  const snippet = business.public_key ? '<script src="https://chat.trendibizz.com/widget.js" data-key="' + business.public_key + '" defer></script>' : '';
  const hosted = slug ? 'https://chat.trendibizz.com/demo/' + slug : '';
  const platform = suggestion?.platform;

  function accentButton(colour: string) {
    const selected = accent.toLowerCase() === colour.toLowerCase();
    return (
      <button key={colour} type="button" onClick={() => setAccent(colour)} aria-label={'Use ' + colour}
        aria-pressed={selected}
        style={{width: 36, height: 36, borderRadius: 999, border: selected ? '3px solid var(--color-text, #111)' : '1px solid var(--color-border)', background: colour, cursor: 'pointer'}} />
    );
  }

  // A business that already has a name and a website is set up. Showing it the welcome wizard again
  // reads as "your setup did not take", so it gets a summary and buttons instead.
  const alreadySetUp = Boolean(business.name.trim() && business.site_url.trim());

  return (
    <div>
      {alreadySetUp && step === 1 ? (
        <Card>
          <Heading level={2}>{business.name} is set up</Heading>
          <p>
            Concierge is working from <strong>{business.site_url}</strong>
            {business.notify_email ? <> and sending notifications to <strong>{business.notify_email}</strong></> : null}.
          </p>
          <p>Change the details, set up call forwarding, or go back to your dashboard:</p>
          <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
            <Button label="Forward your calls" variant="secondary" onClick={() => setStep(3)} />
            <Button label="Edit business details" variant="secondary" onClick={() => setStep(2)} />
            <Button label="Back to dashboard" variant="primary" onClick={onDone} />
          </div>
        </Card>
      ) : null}
      {!alreadySetUp || step > 1 ? (
      <>
            <p>Give us your website and confirm what we found. You do not need to type what we can read.</p>
      <ol style={{display: 'flex', gap: 8, flexWrap: 'wrap', listStyle: 'none', padding: 0}}>
        {['Welcome', 'Your business', 'Phone', 'Finish'].map((label, index) => (
          <li key={label} style={{padding: '6px 12px', borderRadius: 999, border: '1px solid var(--color-border)', background: step === index + 1 ? 'var(--color-accent)' : 'transparent', color: step === index + 1 ? 'var(--color-on-accent)' : 'inherit', fontSize: 13}}>
            {index + 1}. {label}
          </li>
        ))}
      </ol>

      {step === 1 && !alreadySetUp ? (
        <Card>
          <Heading level={2}>How Concierge works</Heading>
          <p>Website chat, email, SMS and phone enquiries come in. Concierge answers from your own business information, captures the contact, books agreed appointments and records everything in your CRM.</p>
          <p>You give us your website and say yes. We read your public pages, show you what we understood, and you confirm it. Anything we could not find is the only thing we ask.</p>
          <Button label="Continue" variant="primary" onClick={() => setStep(2)} />
        </Card>
      ) : null}

      {step === 2 ? (
        <Card>
          <Section dividers={['top']}><Heading level={2}>Your business</Heading></Section>
          <TextInput label="Website" type="url" placeholder="yourbusiness.co.nz" value={website} onChange={setWebsite} />
          <div style={{display: 'flex', gap: 8, marginTop: 8}}>
            <Button label={reading ? 'Reading…' : 'Check my website'} variant="primary" onClick={readWebsite} />
          </div>

          {suggestion ? (
            <div style={{marginTop: 24}}>
              <Heading level={3}>Here is your business as we understand it</Heading>
              <p>Change anything that is wrong. This is saved only when you press "Looks right".</p>

              <div style={{display: 'flex', gap: 16, alignItems: 'center', margin: '16px 0'}}>
                {logoData
                  ? <img src={logoData} alt="Your logo" style={{maxHeight: 96, maxWidth: 320, objectFit: 'contain', background: '#fff', padding: 8, borderRadius: 8, border: '1px solid var(--color-border)'}} />
                  : <div style={{width: 160, height: 96, borderRadius: 8, border: '1px dashed var(--color-border)', display: 'grid', placeItems: 'center', fontSize: 13}}>No logo yet</div>}
                <div>
                  {alternatives.length ? <p style={{fontSize: 13, marginBottom: 6}}>Another image from your site:</p> : null}
                  <div style={{display: 'flex', gap: 8, flexWrap: 'wrap'}}>
                    {alternatives.map((item, index) => (
                      <button key={index} type="button" onClick={() => setLogoData(item.data || null)} title={item.note || 'Use this image'}
                        style={{padding: 4, borderRadius: 8, border: logoData === item.data ? '2px solid var(--color-text, #111)' : '1px solid var(--color-border)', background: '#fff', cursor: 'pointer'}}>
                        <img src={item.data} alt={'Logo option ' + (index + 1)} style={{height: 40, maxWidth: 120, objectFit: 'contain'}} />
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              <TextInput label="Business name" value={name} onChange={setName} />
              <TextInput label="Contact line" value={contact} onChange={setContact} />

              <p style={{marginTop: 16, marginBottom: 6, fontSize: 14}}>Brand colour</p>
              <div style={{display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap'}}>
                {ACCENT_PRESETS.map(accentButton)}
                <input type="color" value={accent} onChange={(event) => setAccent(event.target.value)}
                  aria-label="Pick your own brand colour"
                  style={{width: 40, height: 36, padding: 0, border: '1px solid var(--color-border)', borderRadius: 8, background: 'transparent', cursor: 'pointer'}} />
              </div>
              <p style={{fontSize: 13, opacity: 0.75}}>Current colour: <span style={{display: 'inline-block', width: 14, height: 14, borderRadius: 4, background: accent, verticalAlign: 'middle', border: '1px solid var(--color-border)'}} /> used for buttons and highlights.</p>

              <label style={{display: 'block', marginTop: 16, fontSize: 14}}>Timezone
                <select value={timezone} onChange={(event) => setTimezone(event.target.value)}
                  style={{display: 'block', width: '100%', marginTop: 6, padding: '10px 12px', borderRadius: 8, border: '1px solid var(--color-border)', background: 'transparent', fontSize: 14}}>
                  {TIMEZONES.some(([value]) => value === timezone) ? null : <option value={timezone}>{timezone}</option>}
                  {TIMEZONES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
              </label>

              <div style={{marginTop: 16}}>
                <FileInput label="Replace the logo" value={logo} onChange={(v) => { setLogo((v as File) || null); if (v) setLogoData(null); }} accept="image/*" />
              </div>

              {suggestion.notes.length ? (
                <ul style={{marginTop: 16, paddingLeft: 18, fontSize: 14}}>
                  {suggestion.notes.map((note, index) => <li key={index} style={{marginBottom: 4}}>{note}</li>)}
                </ul>
              ) : null}

              <div style={{display: 'flex', gap: 8, marginTop: 20}}>
                <Button label={busy ? 'Saving…' : 'Looks right'} variant="primary" onClick={saveEverything} />
                <Button label="Check a different website" variant="ghost" onClick={() => { setSuggestion(null); setLogoData(null); }} />
              </div>
            </div>
          ) : (
            <div style={{marginTop: 24}}>
              <p>We have not read your site yet. Press "Check my website" above, or enter your details yourself.</p>
              <TextInput label="Business name" value={name} onChange={setName} />
              <Button label={busy ? 'Saving…' : 'Save and continue'} variant="secondary" onClick={saveEverything} />
            </div>
          )}
        </Card>
      ) : null}

      {step === 3 ? (
        <PhoneForwarding token={token} onContinue={() => setStep(4)}
          consent={<ChannelAsk token={token} channels={['telephone']} question="answer your calls" />} />
      ) : null}

      {step === 4 ? (
        <Card>
          <Section dividers={['top']}><Heading level={2}>Now the chat window</Heading></Section>
          <p>Pick whichever is easiest. You will not need to touch any code, and you do not need to
            know who built your website.</p>

          <div style={{marginTop: 20, padding: 16, border: '1px solid var(--line, #333)', borderRadius: 10}}>
            <Heading level={3}>Easiest: we put it on your site for you</Heading>
            <p style={{fontSize: 14}}>
              Tell us where your site is and we will add the chat window to it, usually the same day.
              Nothing to install, nobody else to contact.
            </p>
            {helpSent ? (
              <p role="status" style={{fontSize: 14}}>
                ✓ Request received. We will do it and email you as soon as it is live.
              </p>
            ) : (
              <div style={{display: 'grid', gap: 10, maxWidth: 460}}>
                <TextInput label="Your website" value={helpSite || website} onChange={setHelpSite} />
                {platform && platform.kind !== 'other' ? (
                  <p style={{fontSize: 13, opacity: 0.8, margin: 0}}>
                    From your site we think it is <strong>{platform.kind === 'wordpress' ? 'WordPress' : platform.kind.charAt(0).toUpperCase() + platform.kind.slice(1)}</strong>
                    {platform.elementor ? ' with Elementor' : ''} — correct us below if that is wrong.
                  </p>
                ) : null}
                <label style={{display: 'grid', gap: 4, fontSize: 14}}>
                  What is your site built with?
                  <select value={helpPlatform} onChange={(e) => setHelpPlatform(e.target.value)}
                          style={{padding: '8px 10px', background: 'transparent', color: 'inherit', border: '1px solid var(--line, #444)', borderRadius: 6}}>
                    <option value="unsure">I am not sure</option>
                    <option value="wordpress">WordPress</option>
                    <option value="wix">Wix</option>
                    <option value="squarespace">Squarespace</option>
                    <option value="shopify">Shopify</option>
                    <option value="webflow">Webflow</option>
                    <option value="other">Something else</option>
                  </select>
                </label>
                <TextInput label="Your name" value={helpName} onChange={setHelpName} />
                <TextInput label="Best phone number" value={helpPhone} onChange={setHelpPhone} />
                <Button label={helpBusy ? 'Sending…' : 'Set it up for me'} variant="primary" onClick={() => {
                  setHelpBusy(true);
                  api('/owner/install-request', 'POST', {
                    website: helpSite || website, platform: helpPlatform,
                    contact_name: helpName, contact_phone: helpPhone,
                  }).then(() => { setHelpSent(true); notify('Request sent — we will email you when it is live.'); })
                    .catch((e) => notify(e instanceof Error ? e.message : 'Could not send the request'))
                    .finally(() => setHelpBusy(false));
                }} />
              </div>
            )}
          </div>

          <PhoneInstall token={token} />

          {hosted ? (
            <div style={{marginTop: 20, padding: 16, border: '1px solid var(--line, #333)', borderRadius: 10}}>
              <Heading level={3}>Or use a chat page we host — working right now</Heading>
              <p style={{fontSize: 14}}>
                Works with no website at all. This is the <strong>chat page</strong> a customer opens to
                message you — it is not the Concierge app. Share the link, or put it in your Facebook and
                Google listings.
              </p>
              <div style={{fontSize: 14}}>
                <p style={{marginTop: 0}}><a href={hosted}>{hosted}</a></p>
                <Button label="Copy link" variant="secondary" onClick={() => { void copyText(hosted).then((ok: boolean) => notify(ok ? 'Link copied.' : 'This browser blocked the clipboard — select the link and copy it.')); }} />
                <p style={{fontSize: 13, opacity: 0.8}}>For the app itself, use the install QR above — this link only opens the chat page.</p>
              </div>
            </div>
          ) : null}

          <details style={{marginTop: 20}}>
            <summary style={{fontSize: 14, cursor: 'pointer'}}>
              If you or someone you know does edit the site, here is the one line of code
            </summary>
            <div style={{marginTop: 12}}>
              <TextArea label="Chat window code" value={snippet} onChange={() => {}} rows={3} />
              <p style={{fontSize: 13, opacity: 0.8}}>
                Put it just before <code>&lt;/body&gt;</code>. If the site has a strict
                Content-Security-Policy it must also allow
                <code> script-src https://chat.trendibizz.com</code> and
                <code> connect-src https://chat.trendibizz.com</code>.
              </p>
              <div style={{display: 'flex', gap: 8, flexWrap: 'wrap', marginTop: 8}}>
                <Button label="Copy the code" variant="secondary" onClick={() => { void copyText(snippet).then((ok: boolean) => { setStatus(ok ? 'Copied.' : 'Select the code above and copy it — this browser blocked the clipboard.'); notify(ok ? 'Code copied.' : 'This browser blocked the clipboard.'); }); }} />
                <Button label={checkingSite ? 'Checking…' : 'Check my site'} variant="secondary" onClick={checkLiveSite} />
              </div>
              {install ? (
                <p role="status" style={{marginTop: 8, fontSize: 14}}>
                  {install.found ? '✓ ' : ''}{install.detail}
                </p>
              ) : null}
            </div>
          </details>

          <Capabilities token={token} />

          <p style={{marginTop: 16}}>Anything you have not allowed yet stays off, and you can switch it on later in the Permissions tab.</p>
          <div style={{marginTop: 16}}>
            <Button label="Open my workspace" variant="primary" onClick={onDone} />
          </div>
        </Card>
      ) : null}

      <div style={{display: 'flex', gap: 8, marginTop: 16}}>
        {step > 1 ? <Button label="Back" variant="ghost" onClick={() => setStep(step - 1)} /> : null}
      </div>
      </>) : null}
      {problem ? <ErrorNote message={problem} /> : null}
      {<StatusLine text={status} />}
    </div>
  );
}

function money(cents: number, currency: string) {
  return new Intl.NumberFormat('en-NZ', {style: 'currency', currency: currency || 'NZD'}).format((cents || 0) / 100);
}

function Bookings({token}: {token: string}) {
  const api = useApi(token);
  const notify = useNotify();
  const [calendar, setCalendar] = useState<{configured?: boolean; connected?: boolean; provider?: string}>({});
  const [appointments, setAppointments] = useState<Record<string, unknown>[]>([]);
  const [role, setRole] = useState('');
  const [enabled, setEnabled] = useState(false);
  const [slot, setSlot] = useState(30);
  const [hours, setHours] = useState<Record<string, {start: string; end: string; open: boolean}>>({
    mon: {start: '09:00', end: '17:00', open: true}, tue: {start: '09:00', end: '17:00', open: true},
    wed: {start: '09:00', end: '17:00', open: true}, thu: {start: '09:00', end: '17:00', open: true},
    fri: {start: '09:00', end: '17:00', open: true}, sat: {start: '09:00', end: '17:00', open: false},
    sun: {start: '09:00', end: '17:00', open: false},
  });

  const [textback, setTextback] = useState<{enabled?: boolean; count_30d?: number; recoveries?: Record<string, unknown>[]}>({});
  const [insights, setInsights] = useState<{insights?: Record<string, unknown>[]; counts_by_outcome?: Record<string, number>}>({});
  const [live, setLive] = useState<Record<string, unknown>[]>([]);
  const [audit, setAudit] = useState<Record<string, unknown>[]>([]);
  const [calendarUrl, setCalendarUrl] = useState('');
  const [extraWindows, setExtraWindows] = useState<Record<string, string[][]>>({});
  const [newAppt, setNewAppt] = useState({name: '', email: '', phone: '', starts_at: '', notes: ''});
  const [supervising, setSupervising] = useState('');
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const days: Array<[string, string]> = [['mon','Monday'],['tue','Tuesday'],['wed','Wednesday'],['thu','Thursday'],['fri','Friday'],['sat','Saturday'],['sun','Sunday']];

  async function load() {
    try {
      const [cal, crm, onboarding, me, missed, calls] = await Promise.all([
        api('/owner/calendar'), api('/owner/crm'), api('/owner/onboarding'), api('/owner/me'),
        api('/owner/missed-calls'), api('/owner/call-insights?limit=10')]);
      setTextback(missed as {enabled?: boolean; count_30d?: number; recoveries?: Record<string, unknown>[]});
      setInsights(calls as {insights?: Record<string, unknown>[]; counts_by_outcome?: Record<string, number>});
      setCalendar(cal as {configured?: boolean; connected?: boolean; provider?: string});
      setAppointments(((crm as {appointments?: Record<string, unknown>[]}).appointments || []));
      setCalendarUrl(String((crm as {calendar_url?: string}).calendar_url || ''));
      const business = (onboarding as {business?: Record<string, unknown>}).business || {};
      setEnabled(Boolean(business.native_booking));
      setSlot(Number(business.slot_minutes) || 30);
      const saved = (business.business_hours || {}) as Record<string, string[][]>;
      const extras: Record<string, string[][]> = {};
      setHours((current) => {
        const next = {...current};
        for (const [key] of days) {
          const windows = saved[key];
          if (Array.isArray(windows) && windows[0]) {
            next[key] = {start: windows[0][0], end: windows[0][1], open: true};
            if (windows.length > 1) extras[key] = windows.slice(1);
          } else if (saved && Object.keys(saved).length) {
            next[key] = {...next[key], open: false};
          }
        }
        return next;
      });
      setExtraWindows(extras);
      setRole((me as {role: string}).role);
      const aud = await api('/owner/supervision?limit=10') as {sessions?: Record<string, unknown>[]};
      setAudit(aud.sessions || []);
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not load bookings'); }
  }
  useEffect(() => { load(); }, [token]);

  // Live calls refresh every few seconds; the console is only useful if it is current.
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const data = await api('/owner/live-calls') as {calls?: Record<string, unknown>[]};
        if (alive) setLive(data.calls || []);
      } catch { /* a blip must not clear the panel */ }
    };
    tick();
    const id = setInterval(tick, 3000);
    return () => { alive = false; clearInterval(id); };
  }, [token]);

  async function takeOverLive(callSid: string) {
    try {
      const result = await api('/owner/live-calls/' + encodeURIComponent(callSid) + '/takeover', 'POST', {reason: 'live takeover from Studio'}) as {caller?: string; ended?: boolean; note?: string};
      setStatus(result.ended ? 'Concierge stopped. Ring ' + (result.caller || 'the caller') + ' back now.' : (result.note || 'Concierge stopped; ring them back now.'));
      notify('Take over: ring ' + (result.caller || 'the caller') + ' back now.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not take over that call'); }
  }

  // Listening is an audio action on the media server, not a transcript view: the owner's own
  // phone rings and is joined to the caller. The caller has already been told this may happen.
  async function superviseLive(callSid: string, mode: 'listen' | 'whisper' | 'join') {
    setSupervising(callSid);
    const said = mode === 'listen'
      ? 'Your phone is ringing — answer to listen. The caller will not hear you.'
      : mode === 'whisper'
        ? 'Your phone is ringing — answer to whisper. Only the caller hears you.'
        : 'Your phone is ringing — answer to join. Everyone on the call hears you.';
    try {
      const result = await api('/owner/live-calls/' + encodeURIComponent(callSid) + '/supervise', 'POST', {mode}) as {number?: string};
      setStatus(said + (result.number ? ' Ringing ' + result.number + '.' : ''));
      notify(said);
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not join that call'); }
    setSupervising('');
  }

  async function stopSupervising(callSid: string) {
    try {
      const result = await api('/owner/live-calls/' + encodeURIComponent(callSid) + '/supervise/stop', 'POST', {}) as {stopped?: number; note?: string};
      setStatus(result.stopped ? 'Stopped listening. The call carries on without you.' : (result.note || 'Nobody was listening to that call.'));
      notify(result.stopped ? 'Stopped listening.' : 'Nobody was listening.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not stop listening'); }
  }

  async function connectCalendar() {
    if (role !== 'owner') { setStatus('Only the business owner can connect the calendar.'); return; }
    const popup = window.open('about:blank', 'concierge-social-oauth', 'width=620,height=760');
    if (!popup) { setStatus('Allow popups for this page to connect Google Calendar.'); return; }
    try {
      const start = await api('/owner/calendar/start', 'POST') as {authorization_url: string; state: string};
      const channel = typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel('concierge-social-oauth:' + start.state) : null;
      let finished = false;
      const finish = async (data: {state?: string; code?: string; error?: string}) => {
        if (finished || !data || data.state !== start.state) return;
        finished = true;
        channel?.close();
        try { popup.close(); } catch { /* ignore */ }
        if (data.error || !data.code) { setStatus('Calendar authorization was cancelled.'); return; }
        try {
          await api('/owner/calendar/finish', 'POST', {state: data.state, code: data.code});
          setStatus('Google Calendar connected.'); notify('Google Calendar connected.');
          await load();
        } catch (e) { setStatus(e instanceof Error ? e.message : 'Calendar connection failed'); }
      };
      if (channel) channel.onmessage = (event) => { void finish(event.data); };
      window.addEventListener('message', (event) => {
        if (event.origin === location.origin && event.data?.type === 'concierge-social-oauth') void finish(event.data);
      });
      popup.location.href = start.authorization_url;
      setStatus('Continue in the Google window.');
    } catch (e) {
      try { popup.close(); } catch { /* ignore */ }
      setStatus(e instanceof Error ? e.message : 'Calendar connection unavailable');
    }
  }

  async function saveBooking() {
    setBusy(true); setStatus('');
    try {
      const businessHours: Record<string, string[][]> = {};
      for (const [key] of days) {
        if (hours[key]?.open) {
          businessHours[key] = [[hours[key].start, hours[key].end], ...(extraWindows[key] || [])];
        }
      }
      await api('/owner/onboarding/profile', 'PATCH', {slot_minutes: Number(slot), business_hours: businessHours});
      // Pressing Save is the acknowledgement; a separate tickbox on top of it was friction.
      await api('/owner/onboarding/native-booking', 'POST', {enabled, acknowledgement: enabled});
      setStatus(enabled ? 'Booking enabled with these hours.' : 'Booking disabled.'); notify(enabled ? 'Booking enabled.' : 'Booking disabled.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save booking settings'); }
    setBusy(false);
  }

  async function createAppointment() {
    if (!newAppt.name.trim() || !newAppt.starts_at) {
      setStatus('Enter the customer name and start time first.');
      return;
    }
    setBusy(true); setStatus('');
    try {
      await api('/owner/appointments', 'POST', {
        name: newAppt.name.trim(),
        email: newAppt.email.trim(),
        phone: newAppt.phone.trim(),
        starts_at: new Date(newAppt.starts_at).toISOString(),
        notes: newAppt.notes.trim(),
      });
      setNewAppt({name: '', email: '', phone: '', starts_at: '', notes: ''});
      setStatus('Appointment booked and synced.');
      notify('Appointment booked.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not book that appointment'); }
    setBusy(false);
  }

  async function updateAppointment(id: string, nextStatus: string) {
    setBusy(true); setStatus('');
    try {
      await api('/owner/appointments/' + encodeURIComponent(id), 'PATCH', {status: nextStatus});
      setStatus('Appointment updated to ' + nextStatus.replace('_', ' ') + '.');
      await load();
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not update that appointment'); }
    setBusy(false);
  }

  async function rotateCalendarFeed() {
    setBusy(true); setStatus('');
    try {
      const res = await api('/owner/calendar/rotate-token', 'POST', {}) as {calendar_url?: string};
      if (res.calendar_url) setCalendarUrl(res.calendar_url);
      setStatus('Calendar feed link rotated. Update any calendar app using the old link.');
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not rotate calendar link'); }
    setBusy(false);
  }

  async function saveTextback(next: boolean) {
    if (role !== 'owner') { setStatus('Only the business owner can change this.'); return; }
    try {
      await api('/owner/missed-calls/textback', 'PUT', {enabled: next});
      setTextback({...textback, enabled: next});
      setStatus(next ? 'Missed-call text-back is on.' : 'Missed-call text-back is off.');
      notify(next ? 'Missed-call text-back is on.' : 'Missed-call text-back is off.');
    } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not save that setting'); }
  }

  return (
    <div>
      <p>Connect the business calendar and choose when Concierge may book appointments.</p>
      <Card>
        <Heading level={2}>Google Calendar</Heading>
        <p>{calendar.connected ? 'Connected.' : calendar.configured ? 'Ready to connect this business’s calendar.' : 'Calendar connection is awaiting Trendi setup.'}</p>
        {calendar.configured && !calendar.connected ? <Button label="Connect Google Calendar" variant="primary" onClick={connectCalendar} /> : null}
        {calendar.connected ? <Button label="Disconnect" variant="ghost" onClick={async () => { try { await api('/owner/calendar', 'DELETE'); await load(); setStatus('Calendar disconnected.'); } catch (e) { setStatus(e instanceof Error ? e.message : 'Could not disconnect'); } }} /> : null}
      </Card>

      {calendarUrl ? (
        <Card>
          <Heading level={2}>Private calendar feed (Apple, Outlook, Google)</Heading>
          <p>Subscribe to this private ICS link from any calendar app to see every Concierge booking automatically.</p>
          <div style={{padding: 10, borderRadius: 6, background: 'var(--color-surface-subtle, rgba(128,128,128,0.1))', fontFamily: 'monospace', wordBreak: 'break-all', marginBottom: 8}}>
            {calendarUrl}
          </div>
          <HStack gap={2} style={{flexWrap: 'wrap'}}>
            <Button label="Copy calendar link" variant="secondary" onClick={() => {
              void navigator.clipboard?.writeText(calendarUrl).then(() => setStatus('Calendar feed link copied.')).catch(() => setStatus('Copy the link above.'));
            }} />
            {role === 'owner' ? <Button label="Rotate link" variant="ghost" isDisabled={busy} onClick={() => void rotateCalendarFeed()} /> : null}
          </HStack>
        </Card>
      ) : null}

      <Card>
        <Heading level={2}>Booking rules</Heading>
        <CheckboxInput label="Allow Concierge to book agreed appointments" value={enabled}
                       onChange={setEnabled} />
        <label style={{display: 'block', margin: '8px 0'}}>
          Appointment length (minutes)
          <input type="number" min={5} max={240} value={slot} onChange={(e) => setSlot(Number(e.target.value) || 30)} style={{display: 'block', padding: 8}} />
        </label>
        <p><strong>Opening hours</strong></p>
        {days.map(([key, label]) => (
          <div key={key} style={{display: 'flex', gap: 8, alignItems: 'center', margin: '6px 0', flexWrap: 'wrap'}}>
            <CheckboxInput label={label} value={hours[key].open}
                           onChange={(open) => setHours({...hours, [key]: {...hours[key], open}})} />
            <input aria-label={label + ' start'} type="time" value={hours[key].start} disabled={!hours[key].open} onChange={(e) => setHours({...hours, [key]: {...hours[key], start: e.target.value}})} />
            <input aria-label={label + ' end'} type="time" value={hours[key].end} disabled={!hours[key].open} onChange={(e) => setHours({...hours, [key]: {...hours[key], end: e.target.value}})} />
          </div>
        ))}
        <Button label={busy ? 'Saving…' : 'Save booking settings'} variant="primary" onClick={saveBooking} />
      </Card>

      {live.length ? (
        <Card>
          <Heading level={2}>Happening now</Heading>
          <p>Listening in rings your own phone and joins it to the call. The caller has been told a team member may listen.</p>
          {live.map((call, index) => (
            <div key={index} style={{borderBottom: '1px solid var(--color-border)', paddingBottom: 8, marginBottom: 8}}>
              <strong>{String(call.caller || 'Caller')}</strong> · {Math.round(Number(call.seconds || 0) / 60)}m {Number(call.seconds || 0) % 60}s
              {!call.caller_has_spoken ? <Badge label="has not spoken" variant="warning" /> : null}
              <div style={{margin: '6px 0'}}>
                {(Array.isArray(call.transcript) ? call.transcript as Array<Record<string, string>> : []).slice(-6).map((turn, i) => (
                  <p key={i} style={{margin: '2px 0'}}><em>{turn.who}:</em> {turn.text}</p>
                ))}
              </div>
              <Button label="Take over — ring them back" variant="primary" onClick={() => takeOverLive(String(call.call_sid))} />
              {(() => {
                const control = (call.media_control || {}) as Record<string, boolean>;
                if (!control.listen) return null;
                const listening = (Array.isArray(call.supervision) ? call.supervision : []) as Array<Record<string, unknown>>;
                if (listening.length) {
                  return (
                    <p style={{margin: '8px 0 0'}}>
                      <Badge label={'Listening: ' + listening.map((leg) => String(leg.mode_label || leg.mode || '')).join(', ')} variant="success" />
                      {' '}<Button label="Stop listening" variant="secondary" onClick={() => stopSupervising(String(call.call_sid))} />
                    </p>
                  );
                }
                const sid = String(call.call_sid);
                return (
                  <p style={{margin: '8px 0 0'}}>
                    <Button label={supervising === sid ? 'Ringing…' : 'Listen in'} variant="secondary" onClick={() => superviseLive(sid, 'listen')} />
                    {' '}<Button label="Whisper" variant="secondary" onClick={() => superviseLive(sid, 'whisper')} />
                    {' '}<Button label="Join" variant="secondary" onClick={() => superviseLive(sid, 'join')} />
                  </p>
                );
              })()}
            </div>
          ))}
        </Card>
      ) : null}

      <Card>
        <Heading level={2}>Who listened</Heading>
        <p>Every time someone listens to a live call it is recorded here — who, which call, and for how long.</p>
        {audit.length ? audit.map((session, index) => {
          const seconds = Number(session.seconds || 0);
          const when = String(session.started_at || '').slice(0, 16).replace('T', ' ');
          return (
            <p key={index} style={{borderBottom: '1px solid var(--color-border)', paddingBottom: 6}}>
              <strong>{String(session.supervisor || 'Owner')}</strong> · {String(session.mode_label || session.mode || '')} · {String(session.caller || session.call_sid || 'call')} · {when}
              {' '}<Badge label={session.open ? 'listening now' : seconds ? Math.floor(seconds / 60) + 'm ' + (seconds % 60) + 's' : 'did not connect'} variant={session.open ? 'success' : seconds ? 'neutral' : 'warning'} />
              {!session.open && session.ended_reason ? <><br /><em>{String(session.ended_reason)}</em></> : null}
            </p>
          );
        }) : <p>Nobody has listened to a call yet. When someone does, it appears here.</p>}
      </Card>

      <Card>
        <Heading level={2}>Recent calls</Heading>
        <p>What happened on each call, in your own words — no transcripts to read.</p>
        {(insights.insights || []).length ? (insights.insights || []).map((call, index) => (
          <p key={index} style={{borderBottom: '1px solid var(--color-border)', paddingBottom: 6}}>
            <Badge label={String(call.outcome || '')} variant={call.outcome === 'booked' ? 'success' : call.outcome === 'unresolved' ? 'warning' : 'neutral'} />
            {' '}<strong>{String(call.from_number || 'Caller')}</strong> · {String(call.started_at || call.created_at || '').slice(0, 16)}
            <br />{String(call.summary || '')}
            {call.next_step ? <><br /><em>Next: {String(call.next_step)}</em></> : null}
          </p>
        )) : <p>No calls analysed yet. Every call your line answers will appear here.</p>}
      </Card>

      <Card>
        <Heading level={2}>Missed-call text-back</Heading>
        <p>
          When someone calls and hangs up before Concierge can help, we text them once with your
          booking link and record it as an enquiry — so the job is not lost. This is included;
          you can switch it off here.
        </p>
        <CheckboxInput label="Text back callers we miss" value={textback.enabled !== false}
                       onChange={(checked) => saveTextback(checked)} />
        <p><strong>{textback.count_30d || 0}</strong> missed caller{(Number(textback.count_30d) === 1) ? '' : 's'} texted back in the last 30 days.</p>
        {(textback.recoveries || []).slice(0, 5).map((row, index) => (
          <p key={index} style={{margin: '4px 0'}}>
            {String(row.contact || '')} · {String(row.status || '')} · {String(row.created_at || '').slice(0, 16)}
          </p>
        ))}
      </Card>

      <Section dividers={['top']}>
        <Heading level={2}>Appointments</Heading>
        <Card>
          <Heading level={3}>Book an appointment manually</Heading>
          <HStack gap={2} vAlign="end" style={{flexWrap: 'wrap'}}>
            <TextInput label="Customer name" value={newAppt.name} onChange={(v) => setNewAppt({...newAppt, name: v})} placeholder="Alex Smith" />
            <TextInput label="Phone" value={newAppt.phone} onChange={(v) => setNewAppt({...newAppt, phone: v})} placeholder="+64 21 000 0000" />
            <TextInput label="Email" value={newAppt.email} onChange={(v) => setNewAppt({...newAppt, email: v})} placeholder="alex@example.com" />
            <label style={{display: 'block'}}>
              Start time
              <input type="datetime-local" aria-label="Appointment start time" value={newAppt.starts_at}
                     onChange={(e) => setNewAppt({...newAppt, starts_at: e.target.value})}
                     style={{display: 'block', padding: 8, borderRadius: 6}} />
            </label>
            <TextInput label="Notes" value={newAppt.notes} onChange={(v) => setNewAppt({...newAppt, notes: v})} placeholder="Optional job details" />
            <Button label="Book appointment" variant="primary" isDisabled={busy} onClick={() => void createAppointment()} />
          </HStack>
        </Card>
        {appointments.length ? (
          <Table
            data={appointments as unknown as Record<string, unknown>[]}
            idKey="id"
            density="compact"
            columns={[
              {key: 'title', header: 'What', width: proportional(2, {minWidth: 180}),
               renderCell: (row) => <strong>{String(row.title || row.name || 'Appointment')}</strong>},
              {key: 'starts_at', header: 'When', width: proportional(2, {minWidth: 170}),
               renderCell: (row) => <Timestamp value={String(row.starts_at || row.start_at || row.start || row.when || '')} format="date_time" />},
              {key: 'contact', header: 'Who', width: proportional(1, {minWidth: 140}),
               renderCell: (row) => String(row.contact || row.email || row.phone || '—')},
              {key: 'status', header: 'Status', width: proportional(1, {minWidth: 110}),
               renderCell: (row) => <Badge label={String(row.status || 'booked')} variant={row.status === 'completed' ? 'success' : row.status === 'cancelled' || row.status === 'no_show' ? 'error' : 'info'} />},
              {key: 'id', header: 'Actions', width: proportional(2, {minWidth: 210}),
               renderCell: (row) => String(row.status || 'booked') === 'booked' ? (
                 <HStack gap={1} style={{flexWrap: 'wrap'}}>
                   <Button label="Complete" variant="secondary" isDisabled={busy} onClick={() => void updateAppointment(String(row.id), 'completed')} />
                   <Button label="No-show" variant="ghost" isDisabled={busy} onClick={() => void updateAppointment(String(row.id), 'no_show')} />
                   <Button label="Cancel" variant="ghost" isDisabled={busy} onClick={() => void updateAppointment(String(row.id), 'cancelled')} />
                 </HStack>
               ) : <span style={{opacity: 0.6}}>—</span>},
            ] as TableColumn<Record<string, unknown>>[]}
          />
        ) : <p>No appointments booked yet. When someone books, it appears here with the time and who it is for.</p>}
      </Section>
      {<StatusLine text={status} />}
    </div>
  );
}

function Reports({token}: {token: string}) {
  const [exportNote, setExportNote] = useState('');

  async function downloadReport() {
    // Not window.open: auth is a bearer token in memory, not a cookie, so a bare navigation sends
    // no credentials and the export answers 401 in a blank tab. Fetch with the header, then hand
    // the bytes to the browser. (The contacts export already learned this the same way.)
    setExportNote('');
    try {
      const response = await fetch('/owner/reports/export.csv?days=30', {
        headers: {Authorization: 'Bearer ' + token}, cache: 'no-store',
      });
      if (!response.ok) throw new Error('The export was refused (' + response.status + ').');
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'concierge-report.csv';
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setExportNote('Downloaded. Enquiries by stage, channel and lost reason, plus quotes by status.');
    } catch (error) {
      setExportNote(error instanceof Error ? error.message : 'Could not download the report');
    }
  }

  const api = useApi(token);
  const [leads, setLeads] = useState<Lead[]>([]);
  const [currency, setCurrency] = useState('NZD');
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [posts, setPosts] = useState<Post[]>([]);
  const [assets, setAssets] = useState<Asset[]>([]);
  const [money30, setMoney30] = useState<Record<string, unknown> | null>(null);
  const [analytics, setAnalytics] = useState<Record<string, unknown> | null>(null);
  const [status, setStatus] = useState('');

  useEffect(() => {
    Promise.all([
      api('/owner/crm'), api('/owner/crm/quotations'), api('/owner/social/posts'),
      api('/owner/media/assets'), api('/owner/revenue?days=30'),
      api('/owner/analytics/summary?days=30').catch(() => null),
    ])
      .then(([crm, q, p, a, rev, an]) => {
        const crmObj = crm as {leads?: Lead[]; currency?: string};
        setLeads(crmObj.leads || []);
        if (crmObj.currency) setCurrency(crmObj.currency);
        setQuotes(q as Quote[]); setPosts(p as Post[]); setAssets(a as Asset[]);
        setMoney30(rev as Record<string, unknown>);
        setAnalytics(an as Record<string, unknown> | null);
      }).catch((e) => setStatus(e instanceof Error ? e.message : 'Could not load reports'));
  }, [token]);

  const quoted = quotes.filter((quote) => ['reviewed', 'accepted'].includes(quote.status)).reduce((sum, quote) => sum + quote.total_cents, 0);
  const displayCurrency = String(money30?.currency || currency || 'NZD');

  return (
    <div>
      <p>A simple view of the work coming in and going out.</p>
      <div style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))'}}>
        <Card><strong style={{fontSize: 28}}><NumberFlow value={leads.length} /></strong><p>Enquiries</p></Card>
        <Card><strong style={{fontSize: 28}}><NumberFlow value={quotes.length} /></strong><p>Quotations</p></Card>
        <Card><strong style={{fontSize: 28}}><NumberFlow value={quoted / 100} format={{style: 'currency', currency: displayCurrency}} /></strong><p>Quoted value</p></Card>
        <Card><strong style={{fontSize: 28}}><NumberFlow value={posts.length} /></strong><p>Social posts</p></Card>
        <Card><strong style={{fontSize: 28}}><NumberFlow value={assets.length} /></strong><p>Media assets</p></Card>
      </div>
      {analytics ? (
        <>
          <Heading level={2}>Service &amp; response quality — last 30 days</Heading>
          <div style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))'}}>
            <Card><strong style={{fontSize: 28}}>{analytics.containment_rate != null ? `${Math.round(Number(analytics.containment_rate) * 100)}%` : '—'}</strong><p>Handled without handoff</p></Card>
            <Card><strong style={{fontSize: 28}}>{analytics.avg_response_seconds != null ? `${Math.round(Number(analytics.avg_response_seconds))}s` : '—'}</strong><p>Avg response time</p></Card>
            <Card><strong style={{fontSize: 28}}>{analytics.csat_avg != null ? `${Number(analytics.csat_avg).toFixed(1)} / 5` : '—'}</strong><p>Customer satisfaction ({String(analytics.csat_responses ?? 0)} ratings)</p></Card>
          </div>
        </>
      ) : null}
      {money30 ? (
        <>
          <Heading level={2}>What it earned — last 30 days</Heading>
          <div style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))'}}>
            <Card><strong style={{fontSize: 28}}>{String(money30.enquiries ?? 0)}</strong>
              <p>Enquiries {money30.enquiries_change_percent === null ? '' : `(${Number(money30.enquiries_change_percent) > 0 ? '+' : ''}${money30.enquiries_change_percent}% vs previous)`}</p></Card>
            <Card><strong style={{fontSize: 28}}>{money(Number(money30.accepted_cents || 0), String(money30.currency || 'NZD'))}</strong>
              <p>Accepted value {money30.accepted_change_percent === null ? '' : `(${Number(money30.accepted_change_percent) > 0 ? '+' : ''}${money30.accepted_change_percent}% vs previous)`}</p></Card>
            <Card><strong style={{fontSize: 28}}>{String(money30.accept_rate_percent ?? 0)}%</strong>
              <p>Accepted of {String(money30.quotes_sent ?? 0)} quotes sent</p></Card>
            <Card><strong style={{fontSize: 28}}>{money(Number(money30.paid_cents || 0), String(money30.currency || 'NZD'))}</strong>
              <p>Confirmed paid · {money(Number(money30.outstanding_cents || 0), String(money30.currency || 'NZD'))} outstanding</p></Card>
          </div>
          <p>
            {(Object.entries((money30.by_channel || {}) as Record<string, {enquiries: number}>)).map(([channel, value]) => (
              <span key={channel} style={{marginRight: 16}}>{channel}: <strong>{value.enquiries}</strong></span>
            ))}
          </p>
          <p role="note"><em>{String(money30.note || '')}</em></p>
        </>
      ) : null}
      <Section dividers={['top']}>
        <Heading level={2}>Take it with you</Heading>
        <p>Every number on this page as a CSV — enquiries by stage, channel and lost reason, and
           quotes by status. It opens in Excel or Sheets.</p>
        <Button label="Download the report (CSV)" variant="secondary"
                onClick={() => void downloadReport()} />
        {exportNote ? <StatusLine text={exportNote} /> : null}
      </Section>
      <Section dividers={['top']}>
        <Heading level={2}>Quotations by status</Heading>
        <Table
          data={['draft', 'reviewed', 'accepted', 'declined', 'void'].map((state) => ({state, count: quotes.filter((quote) => quote.status === state).length}))}
          idKey="state"
          density="compact"
          columns={[
            {key: 'state', header: 'Status', width: proportional(1, {minWidth: 120}),
             renderCell: (row) => <Badge label={String(row.state)} />},
            {key: 'count', header: 'Quotes', width: proportional(1, {minWidth: 90}),
             renderCell: (row) => String(row.count)},
            {key: 'value', header: 'Value', width: proportional(1, {minWidth: 120}),
             renderCell: (row) => money(quotes.filter((quote) => quote.status === row.state).reduce((sum, quote) => sum + quote.total_cents, 0), displayCurrency)},
          ] as TableColumn<Record<string, unknown>>[]}
        />
      </Section>
      <Section dividers={['top']}>
        <Heading level={2}>Latest enquiries</Heading>
        {leads.length ? (
          <Table
            data={leads.slice(0, 10) as unknown as Record<string, unknown>[]}
            idKey="id"
            density="compact"
            columns={[
              {key: 'name', header: 'Who', width: proportional(2, {minWidth: 150}),
               renderCell: (row) => String(row.name || row.email || row.phone || 'Enquiry')},
              {key: 'channel', header: 'Came in by', width: proportional(1, {minWidth: 120}),
               renderCell: (row) => <Badge label={String(row.channel || 'chat')} />},
              {key: 'status', header: 'Status', width: proportional(1, {minWidth: 110}),
               renderCell: (row) => String(row.status || '')},
              {key: 'created_at', header: 'When', width: proportional(1, {minWidth: 160}),
               renderCell: (row) => <Timestamp value={String(row.created_at || '')} format="date_time" />},
            ] as TableColumn<Record<string, unknown>>[]}
          />
        ) : <p>No enquiries yet.</p>}
      </Section>
      {<StatusLine text={status} />}
    </div>
  );
}


function Admin() {
  const [token, setToken] = useState(() => sessionStorage.getItem('adminToken') || '');
  const [inputToken, setInputToken] = useState('');
  const [tenants, setTenants] = useState<Record<string, unknown>[]>([]);
  const [status, setStatus] = useState<{counts?: Record<string, number>; backups?: Array<{name: string; bytes: number; modified: number}>}>({});
  const [error, setError] = useState('');

  async function load(candidate?: string) {
    const activeToken = (candidate ?? token).trim();
    if (!activeToken) { setError('Admin token is required'); return; }
    setError('');
    const headers = {'X-Admin-Token': activeToken, 'Accept': 'application/json'};
    try {
      const [t, s] = await Promise.all([
        fetch('/admin/tenants', {headers}).then((r) => r.ok ? r.json() : Promise.reject(new Error('Admin token rejected'))),
        fetch('/admin/status', {headers}).then((r) => r.ok ? r.json() : Promise.reject(new Error('Admin status unavailable'))),
      ]);
      setTenants(t as Record<string, unknown>[]); setStatus(s);
      sessionStorage.setItem('adminToken', activeToken);
      setToken(activeToken);
    } catch (e) { setError(e instanceof Error ? e.message : 'Admin request failed'); }
  }

  useEffect(() => { if (token) load(token); }, []);

  if (!token) {
    return (
      <div style={{maxWidth: 420, margin: '10vh auto', padding: 24}}>
        <Heading level={1}>Trendi admin</Heading>
        <p>Internal console. The admin token is required.</p>
        <TextInput label="Admin token" type="password" value={inputToken} onChange={setInputToken} />
        <div style={{marginTop: 16}}><Button label="Open console" variant="primary" onClick={() => load(inputToken)} /></div>
        {error ? <ErrorNote message={error} /> : null}
      </div>
    );
  }

  const counts = status.counts || {};
  return (
    <div>
      <div style={{display: 'flex', alignItems: 'center', gap: 12}}>
        <Heading level={1}>Trendi admin</Heading>
        <Button label="Refresh" variant="secondary" onClick={() => load()} />
        <Button label="Sign out" variant="ghost" onClick={() => { sessionStorage.removeItem('adminToken'); setToken(''); }} />
      </div>
      <div style={{display: 'grid', gap: 12, gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', marginBottom: 24}}>
        {Object.entries(counts).map(([key, value]) => <Card key={key}><strong style={{fontSize: 24}}>{key === 'database_bytes' ? Math.round(Number(value) / 1048576) + ' MB' : value}</strong><p>{key.replaceAll('_', ' ')}</p></Card>)}
      </div>
      <Heading level={2}>Tenants</Heading>
      <div style={{display: 'grid', gap: 10, gridTemplateColumns: 'repeat(auto-fill, minmax(260px, 1fr))'}}>
        {tenants.map((tenant, index) => (
          <Card key={index}>
            <strong>{String(tenant.name || tenant.slug)}</strong>
            <p>{String(tenant.slug || '')}</p>
            <p>Phone: {tenant.phone_enabled ? 'enabled' : 'off'}</p>
          </Card>
        ))}
      </div>
      <Heading level={2}>Backups</Heading>
      {status.backups?.length ? status.backups.map((backup) => (
        <p key={backup.name}>{backup.name} · {Math.round(backup.bytes / 1048576)} MB · {new Date(backup.modified * 1000).toLocaleString()}</p>
      )) : <p>No backups found.</p>}
      {error ? <ErrorNote message={error} /> : null}
    </div>
  );
}


function useDomTranslation(locale: string, dictionary: Record<string, string>) {
  useEffect(() => {
    if (locale === 'en' || !dictionary) return;
    const translate = () => {
      const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
      let node: Node | null;
      while ((node = walker.nextNode())) {
        const parent = node.parentElement;
        if (!parent || ['SCRIPT', 'STYLE', 'CODE', 'TEXTAREA', 'INPUT'].includes(parent.tagName)) continue;
        const value = node.nodeValue || '';
        const trimmed = value.trim();
        const translated = dictionary[trimmed];
        if (translated && translated !== trimmed) node.nodeValue = value.replace(trimmed, translated);
      }
      document.querySelectorAll('[placeholder], [aria-label], [title]').forEach((element) => {
        for (const attribute of ['placeholder', 'aria-label', 'title']) {
          const value = element.getAttribute(attribute);
          if (value && dictionary[value.trim()]) element.setAttribute(attribute, dictionary[value.trim()]);
        }
      });
    };
    translate();
    let timer: number | undefined;
    const observer = new MutationObserver(() => {
      window.clearTimeout(timer);
      timer = window.setTimeout(translate, 60);
    });
    observer.observe(document.body, {childList: true, subtree: true, characterData: true});
    return () => { observer.disconnect(); window.clearTimeout(timer); };
  }, [locale, dictionary]);
}

function Shell() {
  const [token, setTokenState] = useState(() => localStorage.getItem('concierge.token') || '');
  function setToken(value: string) {
    setTokenState(value);
    if (value) localStorage.setItem('concierge.token', value);
    else localStorage.removeItem('concierge.token');
  }
  async function signOut() {
    const current = token;
    setToken('');
    if (!current) return;
    try {
      await fetch('/owner/auth/logout', {
        method: 'POST',
        headers: {Accept: 'application/json', Authorization: 'Bearer ' + current},
        cache: 'no-store',
        keepalive: true,
      });
    } catch {
      /* Local token is already cleared; ignore network errors during sign-out. */
    }
  }
  const [tab, setTab] = useState(() => new URLSearchParams(location.search).get('integration') ? 'integrations' : 'home');
  // Whether to open the Setup assistant is the business's answer, not this browser's (Jo, 2026-12-04).
  // It used to be a per-tab flag set only by a fresh link, so any other way in showed an empty dashboard.
  const [needsSetup, setNeedsSetup] = useState(false);
  const [setupLater, setSetupLater] = useState(() => { try { return sessionStorage.getItem('concierge.setupLater') === '1'; } catch { return false; } });
  const [integrationNotice] = useState(() => {
    const params = new URLSearchParams(location.search);
    const provider = params.get('integration');
    const result = params.get('result');
    if (!provider) return '';
    return result === 'connected' ? `${provider} connected successfully.` : `${provider} connection status: ${result || 'updated'}.`;
  });
  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.has('integration') || params.has('result')) {
      params.delete('integration');
      params.delete('result');
      const next = location.pathname + (params.toString() ? '?' + params.toString() : '') + location.hash;
      history.replaceState(null, '', next);
    }
  }, []);
  useEffect(() => {
    if (token === '') { setNeedsSetup(false); return; }
    createApi(token)('/owner/onboarding/progress')
      .then((d) => setNeedsSetup(Boolean((d as {needs_setup?: boolean}).needs_setup)))
      .catch(() => setNeedsSetup(false));
  }, [token]);
  function setupLaterNow() {
    try { sessionStorage.setItem('concierge.setupLater', '1'); } catch { /* banner still shows */ }
    setSetupLater(true); setTab('home');
  }
  async function enableAlerts(): Promise<boolean> {
    try {
      if (!('Notification' in window) || !('serviceWorker' in navigator)) return false;
      const perm = await Notification.requestPermission();
      if (perm !== 'granted') return false;
      const api = createApi(token);
      const keyRes = await api('/owner/push/key') as {public_key?: string};
      if (!keyRes.public_key) return false;
      const reg = await navigator.serviceWorker.ready;
      const sub = await reg.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyRes.public_key});
      const json = sub.toJSON();
      if (json.endpoint && json.keys?.p256dh && json.keys?.auth) {
        await api('/owner/push/subscribe', 'POST', {
          endpoint: json.endpoint,
          keys: {p256dh: json.keys.p256dh, auth: json.keys.auth},
          user_agent: navigator.userAgent.slice(0, 200),
        });
      }
      return true;
    } catch { return false; }
  }
  const [brand, setBrand] = useState<Brand>({name: '', accent: '#c8f560', contact: ''});
  const [canInstall, setCanInstall] = useState(installAvailable());
  const [locale, setLocaleState] = useState(initialLocale);
  const [catalog, setCatalog] = useState<Record<string, string>>(en);
  const [navStrings, setNavStrings] = useState<Record<string, string>>({});
  const [copyStrings, setCopyStrings] = useState<Record<string, string>>({});
  const [mode, setModeState] = useState(() => localStorage.getItem('concierge.mode') || 'system');
  const [layout, setLayoutState] = useState(() => new URLSearchParams(location.search).get('layout') || localStorage.getItem('concierge.layout') || 'sidebar');
  function setLayout(value: string) { setLayoutState(value); localStorage.setItem('concierge.layout', value); }
  function setMode(value: string) { setModeState(value); localStorage.setItem('concierge.mode', value); }
  const tr = (key: string) => navStrings[key] || key;
  useDomTranslation(locale, copyStrings);
  function setLocale(value: string) { setLocaleState(value); localStorage.setItem('concierge.locale', value); }
  useEffect(() => {
    const loader = localeLoaders['./locales/' + locale + '.json'];
    if (loader) loader().then((module) => setCatalog(module.default)).catch(() => setCatalog(en));
    else setCatalog(en);
  }, [locale]);
  useEffect(() => {
    const navLoader = navLoaders['./i18n/nav/' + locale + '.json'];
    const copyLoader = copyLoaders['./i18n/copy/' + locale + '.json'];
    Promise.all([
      navLoader ? navLoader().then((m) => m.default) : Promise.resolve({}),
      copyLoader ? copyLoader().then((m) => m.default) : Promise.resolve({}),
    ]).then(([nav, copy]) => { setNavStrings(nav); setCopyStrings(copy); }).catch(() => undefined);
  }, [locale]);
  useEffect(() => {
    document.documentElement.lang = locale;
    document.documentElement.dir = locale.startsWith('ar') || locale.startsWith('he') ? 'rtl' : 'ltr';
  }, [locale]);
  useEffect(() => {
    if (localStorage.getItem('concierge.locale') || new URLSearchParams(location.search).get('lang')) return;
    api('/owner/locale').then((data) => { const suggested = (data as {locale?: string}).locale; if (suggested && hasLocale(suggested)) setLocaleState(suggested); }).catch(() => undefined);
  }, []);
  const theme = useMemo(() => defineTheme({name: 'tenant-' + (brand.name || 'concierge'), extends: neutralTheme, tokens: {'--color-accent': brand.accent || '#c8f560', '--color-on-accent': '#101408'}}), [brand.name, brand.accent]);
  const api = useApi(token);

  useEffect(() => {
    document.title = brand.name ? brand.name + ' — Concierge' : 'Concierge';
  }, [brand.name]);

  useEffect(() => {
    // A stale worker is worse than no worker: it can answer navigations from an old cache and a
    // hard refresh does not always clear it. Register by full URL with updateViaCache none, drop
    // any other Studio registration, and reload once when the new worker takes control.
    if ('serviceWorker' in navigator) {
      const container = navigator.serviceWorker;
      container.getRegistrations().then((registrations) => {
        for (const registration of registrations) {
          const script = (registration.active || registration.waiting || registration.installing)?.scriptURL || '';
          if (script.includes('/studio/') && !script.endsWith('/studio/sw-v2.js')) void registration.unregister();
        }
      }).catch(() => undefined);
      container.addEventListener('controllerchange', () => {
        const key = 'concierge:sw-reloaded';
        if (sessionStorage.getItem(key)) return;
        sessionStorage.setItem(key, '1');
        window.location.reload();
      });
      container.register('/studio/sw-v2.js', {updateViaCache: 'none'})
        .then((registration) => registration.update())
        .catch(() => undefined);
    }
    return onInstallChange(setCanInstall);
  }, []);

  // A rejected session drops back to sign-in instead of leaving the page in an error state.
  useEffect(() => {
    const handler = () => setToken('');
    window.addEventListener('concierge:sign-out', handler);
    return () => window.removeEventListener('concierge:sign-out', handler);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!token) return;
    api('/owner/media/brand').then((b) => setBrand({name: b.name || '', accent: b.accent || '#c8f560', contact: b.contact || '', logo: b.logo_data || null})).catch(() => undefined);
  }, [token]);

  // Every hook must be declared before the signed-out return below. A hook after a conditional
  // return changes the hook count when the invitation flow sets a token, and React then throws
  // "Rendered more hooks than during the previous render" (error #310) — the first thing a new
  // owner saw after clicking their invite link was the error boundary (2026-11-15).
  const [folded, setFolded] = useState<Record<string, boolean>>(() => {
    try { return JSON.parse(localStorage.getItem('concierge:nav-folded') || '{}'); } catch { return {}; }
  });

  // An invitation in the URL outranks whatever session this browser already holds. A stored
  // token used to win: opening a client's invitation on a machine signed in as another business
  // landed in the other business, and the invitation was never redeemed (reported 2026-11-16 —
  // a Trendibizz invite opened ACME). The link is explicit intent; switch to it.
  if (location.hash.startsWith('#invite=')) {
    return (
      <Theme theme={theme}>
        <InternationalizationProvider locale={locale} messages={{...CATALOGS, [locale]: catalog}}>
          <Invite onToken={setToken} />
        </InternationalizationProvider>
      </Theme>
    );
  }

  if (!token) {
    return (
      <Theme theme={theme}>
        <InternationalizationProvider locale={locale} messages={{...CATALOGS, [locale]: catalog}}>
          <Login locale={locale} setLocale={setLocale} tr={tr} onToken={setToken} />
        </InternationalizationProvider>
      </Theme>
    );
  }

  // The visible state is `folded[group] ?? default`, and Settings defaults to folded. Toggling
  // `!current[name]` therefore computed !undefined = true on the first click and did nothing:
  // measured live 2026-11-15, the Settings header needed two clicks before Setup, Channels and
  // permissions, Team, Your CRM or Saved replies could be reached at all.
  const toggleGroup = (name: string, hidden: boolean) => setFolded((current) => {
    const next = {...current, [name]: !hidden};
    try { localStorage.setItem('concierge:nav-folded', JSON.stringify(next)); } catch { /* private mode */ }
    return next;
  });

  const NAV: {group: string; colour: string; items: {tab: string; label: string; glyph: string}[]}[] = [
    {group: 'Overview', colour: '#7c5cff', items: [
      {tab: 'home', label: 'Home', glyph: 'home'},
    ]},
    {group: 'Customers', colour: '#22d3ee', items: [
      {tab: 'crm', label: 'Enquiries', glyph: 'chat'},
      {tab: 'texts', label: 'Inbox', glyph: 'chat'},
      {tab: 'contacts', label: 'Contacts', glyph: 'users'},
      {tab: 'companies', label: 'Companies', glyph: 'box'},
      {tab: 'bookings', label: 'Bookings', glyph: 'calendar'},
    ]},
    {group: 'Sales', colour: '#fbbf24', items: [
      {tab: 'pipeline', label: 'Pipeline', glyph: 'chart'},
      {tab: 'quotes', label: 'Quotes', glyph: 'quote'},
      {tab: 'invoices', label: 'Invoices', glyph: 'folder'},
      {tab: 'products', label: 'Products', glyph: 'box'},
    ]},
    {group: 'Marketing', colour: '#f472b6', items: [
      {tab: 'social', label: 'Social', glyph: 'megaphone'},
      {tab: 'media', label: 'Marketing media', glyph: 'image'},
    ]},
    {group: 'Insights', colour: '#34d399', items: [
      {tab: 'reports', label: 'Reports', glyph: 'chart'},
    ]},
    {group: 'Settings', colour: '#94a3b8', items: [
      {tab: 'setup', label: 'Setup', glyph: 'gear'},
      {tab: 'permissions', label: 'Channels and permissions', glyph: 'shield'},
      {tab: 'team', label: 'Team', glyph: 'handshake'},
      {tab: 'yourcrm', label: 'Your CRM', glyph: 'folder'},
      {tab: 'integrations', label: 'Integrations & API', glyph: 'folder'},
      {tab: 'replies', label: 'Saved replies', glyph: 'chat'},
      {tab: 'knowledge', label: 'What Concierge knows', glyph: 'folder'},
      {tab: 'privacy', label: 'Privacy requests', glyph: 'shield'},
      {tab: 'billing', label: 'Billing and invoices', glyph: 'folder'},
    ]},
  ];

  const HERO: Record<string, {title: string; line: string}> = {
    home: {title: (brand.name || 'Your business') + ' — ' + greeting(), line: 'Here is what is happening: the enquiries that came in, the quotes waiting on you, and the money on its way.'},
    pipeline: {title: 'Pipeline', line: 'Every deal by the stage it has reached, with the value on the table and the forecast it supports.'},
    texts: {title: 'Inbox', line: 'Every text and website chat, with what Concierge said and what you said. Take over any customer, reply yourself, then hand back.'},
    crm: {title: 'Enquiries', line: 'Every enquiry from chat, email, SMS and the phone lands here, with the conversation and the next step.'},
    contacts: {title: 'Contacts', line: 'Everyone you have ever dealt with, in one place.'},
    companies: {title: 'Companies', line: 'The businesses behind your contacts, with the work and the value that belongs to each one.'},
    bookings: {title: 'Bookings', line: 'Your calendar, with the jobs that customers booked themselves.'},
    quotes: {title: 'Quotes', line: 'What you have quoted, what was accepted, and what is still with the customer.'},
    invoices: {title: 'Invoices', line: 'Customer invoices issued from accepted quotes, their balances, and payment links.'},
    products: {title: 'Products', line: 'Your prices and rates. Concierge never invents one of these.'},
    social: {title: 'Social', line: 'Draft posts in your voice — nothing publishes until you say so.'},
    media: {title: 'Marketing media', line: 'The photos and clips worth posting, ready to reuse.'},
    reports: {title: 'Reports', line: 'What you earned, what you quoted, and what is still open.'},
    permissions: {title: 'Channels and permissions', line: 'What Concierge may do for this business, and what it has to work with. Change anything here whenever you like.'},
    setup: {title: 'Onboarding & Setup Hub', line: 'Walk through all 7 stages piece by piece — test every channel live and launch with confidence.'},
    team: {title: 'Team', line: 'Who can get in, and what each of them can do.'},
    replies: {title: 'Saved replies', line: 'The answers you send often, written once and ready to reuse.'},
    knowledge: {title: 'What Concierge knows', line: 'Teach it your services, prices and rules. It answers customers from this and nothing else.'},
    privacy: {title: 'Privacy requests', line: 'Customers asking what you hold on them, or asking you to delete it. The legal limit is 20 working days.'},
    billing: {title: 'Billing and invoices', line: 'Your Concierge subscription, your card, and every tax invoice.'},
    yourcrm: {title: 'Your own CRM', line: 'Keep the tools you already use — Concierge can send everything there.'},
    integrations: {title: 'Integrations and API keys', line: 'Connect Xero, Microsoft 365, Google Calendar or ServiceM8, and manage webhooks and API keys for Zapier or Make.'},
  };

  const hero = HERO[tab] || {title: '', line: ''};

  const content = (
    <>
      {needsSetup && !setupLater ? <Suspense fallback={null}><SetupAssistant token={token} onLater={setupLaterNow}
        onDone={() => { setNeedsSetup(false); celebrateOnce(brand.name); setTab('home'); }} /></Suspense> : null}
      {needsSetup && setupLater && tab === 'home' ? <div className="c-setup-banner" role="status">
        <span>Setup is not finished, so Concierge cannot answer for your business yet.</span>
        <Button label="Continue setup" variant="primary" onClick={() => {
          try { sessionStorage.removeItem('concierge.setupLater'); } catch { /* ignore */ }
          setSetupLater(false);
        }} />
      </div> : null}
      {/* Pausing something that has never run is not a first step: keep it off the setup wizard. */}
      {tab !== 'setup' ? <PauseStrip token={token} /> : null}
      {integrationNotice ? <StatusLine text={integrationNotice} /> : null}
      <TranslationNote locale={locale} />
      {/* The hero belongs on every tab, setup included: it is the page's only heading there. */}
      <div className="c-hero">
        <h1>{hero.title}</h1>
        <p>{hero.line}</p>
      </div>
      {tab === 'texts' ? <ChannelAsk token={token} channels={['sms_read', 'sms_send']} question="handle your texts" /> : null}
      {tab === 'crm' ? <ChannelAsk token={token} channels={['telephone', 'call_recording']} question="answer and record calls" /> : null}
      {tab === 'social' ? <ChannelAsk token={token} channels={['social']} question="publish your social posts" /> : null}
      <Suspense fallback={<p style={{padding: 24}}>Loading…</p>}>{tab === 'home' ? <Suspense fallback={<p style={{padding: 24}}>Loading dashboard…</p>}><Home token={token} brand={brand} /></Suspense> : tab === 'pipeline' ? <Suspense fallback={<p style={{padding: 24}}>Loading the sales board…</p>}><Pipeline token={token} /></Suspense> : tab === 'setup' ? <OnboardingHub token={token} brand={brand} setBrand={setBrand} onNavigate={setTab} onDone={() => { celebrateOnce(brand.name); setTab('home'); }} phoneStep={<PhoneForwarding token={token} consent={<ChannelAsk token={token} channels={['telephone']} question="answer your calls" />} />} /> : tab === 'products' ? <Suspense fallback={<p style={{padding: 24}}>Loading products…</p>}><ProductsPage token={token} /></Suspense> : tab === 'bookings' ? <Bookings token={token} /> : tab === 'reports' ? <Reports token={token} /> : tab === 'quotes' ? <Suspense fallback={<p style={{padding: 24}}>Loading quotes…</p>}><Quotes token={token} brand={brand} /></Suspense> : tab === 'invoices' ? <Invoices token={token} /> : tab === 'texts' ? <Suspense fallback={<p style={{padding: 24}}>Loading texts…</p>}><Texts token={token} /></Suspense> : tab === 'crm' ? <Suspense fallback={<p style={{padding: 24}}>Loading enquiries…</p>}><Crm token={token} /></Suspense> : tab === 'contacts' ? <Suspense fallback={<p style={{padding: 24}}>Loading contacts…</p>}><Contacts token={token} /></Suspense> : tab === 'companies' ? <Suspense fallback={<p style={{padding: 24}}>Loading companies…</p>}><Companies token={token} /></Suspense> : tab === 'permissions' ? <Suspense fallback={<p style={{padding: 24}}>Loading permissions…</p>}><PermissionsPage token={token} onDone={() => setTab('home')} /></Suspense> : tab === 'team' ? <Team token={token} /> : tab === 'yourcrm' ? <YourCrm token={token} /> : tab === 'integrations' ? <Integrations token={token} /> : tab === 'knowledge' ? <Knowledge token={token} /> : tab === 'privacy' ? <Privacy token={token} /> : tab === 'billing' ? <Billing token={token} /> : tab === 'replies' ? <Suspense fallback={<p style={{padding: 24}}>Loading saved replies…</p>}><SavedReplies token={token} /></Suspense> : tab === 'social' ? <Suspense fallback={<p style={{padding: 24}}>Loading social…</p>}><Social token={token} brand={brand} /></Suspense> : <Suspense fallback={<p style={{padding: 24}}>Loading media…</p>}><Media token={token} /></Suspense>}</Suspense>
      {tab === 'home' && !needsSetup && !isInstalled() ? <div style={{padding: '0 24px 24px'}}><PhoneInstall token={token} /></div> : null}
    </>
  );

  const initials = (brand.name || 'Concierge').split(/\s+/).filter(Boolean).slice(0, 2).map((w: string) => w[0]?.toUpperCase() || '').join('');

  return (
    <Theme theme={theme} mode={mode as 'light' | 'dark' | 'system'}>
    <NotifyProvider>
    <InternationalizationProvider locale={locale} messages={{...CATALOGS, [locale]: catalog}}>
    <div className="c-shell">
      <div className="c-brand">
        {brand.logo ? <img src={brand.logo} alt="" style={{height: 42, width: 'auto', borderRadius: 12}} /> : brand.name ? <div className="c-brand-mark">{initials || 'C'}</div> : <svg width="42" height="42" viewBox="0 0 100 100" aria-hidden="true" style={{flex: 'none', borderRadius: 11}}><rect width="100" height="100" rx="22" fill="#7142d6"/><circle cx="50" cy="31" r="5" fill="#fff"/><path d="M22 68 A28 28 0 0 1 78 68 Z" fill="#fff"/><rect x="16" y="72" width="68" height="8" rx="4" fill="#fff"/><circle cx="39" cy="57" r="4" fill="#7142d6"/><circle cx="50" cy="57" r="4" fill="#7142d6"/><circle cx="61" cy="57" r="4" fill="#7142d6"/></svg>}
        <div>
          <div className="c-brand-name">{brand.name || 'Concierge'}</div>
          <div className="c-brand-sub">
            Powered by <strong>Trendi</strong> · <VersionLabel /><a href="/privacy">Privacy</a>
          </div>
        </div>
      </div>

      <header className="c-topbar">
        <select aria-label="Colour mode" value={mode} onChange={(e) => setMode(e.target.value)} style={{padding: 8, borderRadius: 10, border: '1px solid var(--color-border)'}}>
          <option value="system">System</option><option value="light">Light</option><option value="dark">Dark</option>
        </select>
        <select aria-label={tr('Language')} value={locale} onChange={(e) => setLocale(e.target.value)} style={{padding: 8, borderRadius: 10, border: '1px solid var(--color-border)'}}>
          {LOCALES.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
        </select>
        {layout === 'tabs' ? <TabList value={tab} onChange={setTab}>
          <Tab value="home" label={tr('Home')} />
          <Tab value="texts" label={tr('Inbox')} />
          <Tab value="crm" label={tr('Enquiries')} />
          <Tab value="pipeline" label={tr('Pipeline')} />
          <Tab value="quotes" label={tr('Quotes')} />
          <Tab value="invoices" label={tr('Invoices')} />
          <Tab value="bookings" label={tr('Bookings')} />
          <Tab value="contacts" label={tr('Contacts')} />
          <Tab value="companies" label={tr('Companies')} />
          <Tab value="products" label={tr('Products')} />
          <Tab value="reports" label={tr('Reports')} />
          <Tab value="setup" label={tr('Setup')} />
          <Tab value="permissions" label={tr('Permissions')} />
          <Tab value="replies" label={tr('Saved replies')} />
          <Tab value="team" label={tr('Team')} />
          <Tab value="yourcrm" label={tr('Your CRM')} />
          <Tab value="integrations" label={tr('Integrations & API')} />
          <Tab value="knowledge" label={tr('What Concierge knows')} />
          <Tab value="privacy" label={tr('Privacy requests')} />
          <Tab value="billing" label={tr('Billing and invoices')} />
          <Tab value="social" label={tr('Social')} />
          <Tab value="media" label={tr('Marketing media')} />
        </TabList> : null}
        <select aria-label="Navigation layout" value={layout} onChange={(e) => setLayout(e.target.value)} style={{padding: 8, borderRadius: 10, border: '1px solid var(--color-border)'}}><option value="tabs">Top tabs</option><option value="sidebar">Sidebar</option></select>
        <div className="c-topbar-spacer" />
        <Button label={tr('Jump')} variant="secondary" onClick={() => window.dispatchEvent(new CustomEvent('concierge:cmdk'))} />
        {token && !needsSetup ? <Suspense fallback={null}><FirstRunTour token={token} enableAlerts={enableAlerts} goto={setTab} /></Suspense> : null}
        <Suspense fallback={null}><TabGuideDrawer tab={tab} onOpenOnboarding={() => setTab('setup')} /></Suspense>
        <Button label={tr('Enable alerts')} variant="secondary" onClick={() => { void enableAlerts(); }} />
        {!isInstalled() ? <Button label={tr('Install app')} variant="secondary" onClick={() => {
          if (canInstall) void promptInstall();
          else location.href = '/studio/install';
        }} /> : null}
        <Button label={tr('Sign out')} variant="ghost" onClick={() => void signOut()} />
      </header>

      <nav className="c-nav" aria-label="Sections">
        <CmdK commands={NAV.flatMap((group) => group.items.map((item) => ({
          id: item.tab, label: item.label, group: group.group, run: () => setTab(item.tab),
        })))} />
        {NAV.map((group) => {
          // Every group folds. Settings starts folded after install: the customer should not be
          // told to set anything up once it is running, but it stays one click away for changes.
          const isSettings = group.group === 'Settings';
          const hidden = folded[group.group] ?? isSettings;
          return (
          <div className="c-nav-group" key={group.group}>
            <button type="button" className="c-nav-label" aria-expanded={!hidden}
                    onClick={() => toggleGroup(group.group, hidden)}
                    style={{display: 'flex', alignItems: 'center', gap: 8, width: '100%', background: 'none', border: 0, cursor: 'pointer', color: 'inherit', textAlign: 'left'}}>
              <span className="c-nav-dot" style={{background: group.colour}} />{tr(group.group)}
              <span aria-hidden="true" style={{marginLeft: 'auto', opacity: 0.5, fontSize: 11}}>{hidden ? '▸' : '▾'}</span>
            </button>
            {hidden ? null : group.items.map((item) => (
              <button key={item.tab} type="button" className="c-nav-item" data-active={tab === item.tab}
                      aria-current={tab === item.tab ? 'page' : undefined} onClick={() => setTab(item.tab)}>
                <span className="c-nav-glyph" style={{color: group.colour, display: 'inline-flex'}}><Icon name={item.glyph} colour={group.colour} /></span>
                {tr(item.label)}
              </button>
            ))}
          </div>
          );
        })}
      </nav>

      <main className="c-content">{content}</main>
    </div>
    </InternationalizationProvider>
    </NotifyProvider>
    </Theme>
  );
}

export default function App() {
  return location.hash === '#admin' ? <Theme theme={neutralTheme}><Admin /></Theme> : <Shell />;
}
