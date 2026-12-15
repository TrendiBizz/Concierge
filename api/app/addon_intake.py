"""Build review-only provisioning manifests. No provider calls."""
import json
import math
import secrets
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, ValidationError

from . import owner_auth

router = APIRouter()
catalogs = {c["catalog_id"]: c for c in json.loads(
    Path(__file__).with_name("data").joinpath("addons.json").read_text(encoding="utf8"))}


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)
    catalog_id: str
    business_type: str
    selected_addons: list[str] = Field(min_length=1, max_length=37)
    intake_data: dict[str, dict[str, str | bool | int | float]] = Field(default_factory=dict, max_length=37)


class Preview(Selection):
    client_name: str = Field(min_length=1, max_length=120)
    client_email: str = Field(max_length=320)


@router.get("/api/onboarding/catalog/concierge")
def concierge_catalog():
    return catalog("concierge")


@router.get("/api/onboarding/catalog/seo")
def seo_catalog():
    return catalog("seo")



def catalog(kind: str):
    c = catalogs.get(kind.removesuffix("_addons") + "_addons")
    if not c:
        raise HTTPException(404, "Unknown catalog")
    return {**c, "addons": [{k: a[k] for k in ("id", "category", "name", "customer_outcome", "intake_fields")}
                             for a in c["addons"]]}


def valid(field, value):
    t = field["type"]
    if isinstance(value, str) and (not value.strip() or len(value) > 600):
        return False
    if value is None or value == "":
        return not field["required"]
    if t == "checkbox":
        return isinstance(value, bool) and (value or not field["required"])
    if t == "number":
        try:
            return not isinstance(value, bool) and math.isfinite(float(value))
        except (ValueError, OverflowError):
            return False
    if not isinstance(value, str) or len(value) > 600:
        return False
    try:
        if t == "email":
            owner_auth.clean_email(value)
        if t == "url":
            url = TypeAdapter(HttpUrl).validate_python(value)
            if url.username or url.password:
                return False
    except (ValueError, ValidationError):
        return False
    return t != "select" or value in field["options"]


def build(s, kind, name, email):
    c = catalogs.get(s.catalog_id)
    if not c or s.catalog_id != kind + "_addons" or s.business_type not in c["business_types"]:
        raise HTTPException(400, "Check your product and business type.")
    ids = dict.fromkeys(s.selected_addons)
    products = {a["id"]: a for a in c["addons"]}
    if ids.keys() - products.keys() or s.intake_data.keys() - ids.keys():
        raise HTTPException(400, "Check selected add-ons.")
    queue = []
    for key in ids:
        a = products[key]
        answers = s.intake_data.get(key, {})
        fields = {f["key"]: f for f in a["intake_fields"]}
        if answers.keys() - fields.keys():
            raise HTTPException(400, "Unknown intake field.")
        for k, field in fields.items():
            if not valid(field, answers.get(k)):
                raise HTTPException(400, "Check " + field["label"])
        queue.append(dict(addon_id=key, addon_name=a["name"], category=a["category"],
                          intake_submitted=answers, setup_steps=a["setup_steps"],
                          smoke_test_verification=a["smoke_test_verification"],
                          status="pending_provisioning", smoke_test_passed=False))
    try:
        address = owner_auth.clean_email(email)
    except ValueError:
        raise HTTPException(400, "Check your email address.") from None
    if not name.strip():
        raise HTTPException(400, "Enter your business name or site.")
    return dict(manifest_id="trd_" + secrets.token_hex(6), created_at=datetime.now(timezone.utc).isoformat(),
                catalog_id=s.catalog_id, version=c["version"], product_line=c["product_line"],
                business_type=s.business_type, business_type_label=c["business_types"][s.business_type]["label"],
                client_name=name, client_email=address, privacy_local_mode="private_local_edition" in ids,
                selected_count=len(ids), provisioning_queue=queue,
                handoff_checklist=dict(selection_manifest_locked=True, credentials_and_consents_verified=False,
                                       all_smoke_tests_passed=False, welcome_pack_sent=False))


@router.post("/api/onboarding/addons")
def preview(body: Preview):
    return {"ok": True, "manifest": build(body, body.catalog_id.removesuffix("_addons"),
                                          body.client_name, body.client_email)}
