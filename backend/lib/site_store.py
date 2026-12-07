"""Private object-store publishing for the public website's briefing data.

The website build used to call the desk (through a tunnel) to fetch the daily briefings. That made
the desk's availability a hard dependency of the public site. Instead, after each run the desk
uploads the sanitized briefing payload to a PRIVATE bucket (Cloudflare R2 or any S3-compatible
store); the website build reads it with a read-only key. The bucket is never public.

  <prefix>/briefings.json   {"generated_at": ..., "briefings": [ <lib.publish.public_briefing>, ... ]}

This is exactly the payload GET /api/publish/briefings returns, so the website parser is unchanged.
It has its own connection settings (endpoint, access key ID, secret). Any of those left blank fall
back to the ones configured for Backups, so one shared key also works. The secret is encrypted at rest.
Config lives in desk_config.site_store.
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timezone
from typing import Any, Dict

from lib import backup, config_secrets
from lib.db import db
from lib.publish import public_briefing

logger = logging.getLogger(__name__)

_KEY = {"key": "singleton"}
OBJECT_NAME = "briefings.json"
DEFAULTS: Dict[str, Any] = {
    "enabled": False, "bucket": "", "prefix": "briefings",
    "endpoint_url": "", "region": "",
    "access_key_id": "", "secret_access_key": "",  # the two keys are stored encrypted
}
_SECRETS = ("access_key_id", "secret_access_key")
_BUCKET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,62}$")
_lock = asyncio.Lock()


# ---------------------------------------------------------------- config

async def _raw() -> Dict[str, Any]:
    doc = await db.desk_config.find_one(_KEY, {"_id": 0, "site_store": 1}) or {}
    return doc.get("site_store") or {}


async def get_config() -> Dict[str, Any]:
    """Effective own config; the two keys come back decrypted (server-side use only)."""
    raw = await _raw()
    cfg = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    for k in _SECRETS:
        cfg[k] = config_secrets.dec(raw.get(k, ""))
    return cfg


async def storage_config() -> Dict[str, Any]:
    """The connection to use: this panel's own values, falling back to Backups for anything blank."""
    b = await backup.get_config()
    c = await get_config()
    out = {**b, "bucket": c["bucket"], "prefix": c["prefix"]}
    for k in ("endpoint_url", "region", "access_key_id", "secret_access_key"):
        if c[k]:
            out[k] = c[k]
    if c["endpoint_url"] and not c["region"]:
        out["region"] = ""  # let the client pick (R2 -> auto) instead of inheriting Backups' region
    if c["endpoint_url"]:
        out["addressing_style"] = "path"
    return out


def configured(storage: Dict[str, Any]) -> bool:
    return bool(storage["bucket"] and storage["access_key_id"] and storage["secret_access_key"])


def object_key(prefix: str) -> str:
    return f"{prefix}/{OBJECT_NAME}" if prefix else OBJECT_NAME


def validate_patch(patch: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "endpoint_url" in patch:
        ep = str(patch["endpoint_url"] or "").strip().rstrip("/")
        if ep and not re.match(r"^https?://[^\s/]+$", ep):
            raise ValueError("Endpoint must be a full URL such as https://<account>.r2.cloudflarestorage.com")
        out["endpoint_url"] = ep
    if "region" in patch:
        out["region"] = str(patch["region"] or "").strip()
    if "enabled" in patch:
        out["enabled"] = bool(patch["enabled"])
    if "bucket" in patch:
        bucket = str(patch["bucket"] or "").strip()
        if bucket and not _BUCKET_RE.match(bucket):
            raise ValueError("That doesn't look like a valid bucket name")
        out["bucket"] = bucket
    if "prefix" in patch:
        prefix = str(patch["prefix"] or "").strip().strip("/")
        if prefix and (not re.fullmatch(r"[A-Za-z0-9._/-]{1,100}", prefix) or ".." in prefix.split("/")):
            raise ValueError("The folder may only contain letters, numbers, dots, dashes, underscores and slashes")
        out["prefix"] = prefix
    return out


async def save_config(patch: Dict[str, Any]) -> None:
    """Persist a validated patch. Blank key fields are ignored (keep what's saved)."""
    sets = {
        f"site_store.{k}": v
        for k, v in validate_patch({k: v for k, v in patch.items() if k not in _SECRETS}).items()
    }
    for k in _SECRETS:
        val = str(patch.get(k) or "").strip()
        if val:
            sets[f"site_store.{k}"] = config_secrets.enc(val)
    if sets:
        await db.desk_config.update_one(_KEY, {"$set": sets}, upsert=True)


async def public_config() -> Dict[str, Any]:
    c = await get_config()
    st = await storage_config()
    raw = await _raw()
    own = bool(c["access_key_id"] and c["secret_access_key"])
    return {
        **{k: v for k, v in c.items() if k not in _SECRETS},
        "access_key_id_mask": config_secrets.mask(c["access_key_id"]),
        "secret_access_key_set": bool(c["secret_access_key"]),
        "using_backup_keys": not own and bool(st["access_key_id"] and st["secret_access_key"]),
        "endpoint_effective": st["endpoint_url"],
        "credentials_ready": bool(st["access_key_id"] and st["secret_access_key"]),
        "configured": configured(st),
        "object_key": object_key(c["prefix"]),
        "last": raw.get("last"),
    }


# ---------------------------------------------------------------- publish

async def build_payload() -> Dict[str, Any]:
    """The sanitized public payload: complete briefings only, newest first."""
    docs = await db.briefings.find({"status": "complete"}).sort("date", -1).to_list(5000)
    out = []
    for d in docs:
        d.pop("_id", None)
        pb = public_briefing(d)
        if pb:
            out.append(pb)
    return {"generated_at": datetime.now(timezone.utc).isoformat(), "briefings": out}


def _put_sync(storage: Dict[str, Any], key: str, body: bytes) -> None:
    s3 = backup._client(storage)
    s3.put_object(
        Bucket=storage["bucket"], Key=key, Body=body,
        ContentType="application/json", CacheControl="no-store",
    )
    head = s3.head_object(Bucket=storage["bucket"], Key=key)
    if head["ContentLength"] != len(body):
        raise RuntimeError("Uploaded size doesn't match; the published file may be incomplete.")


async def _record(result: Dict[str, Any]) -> None:
    last = {k: result[k] for k in ("at", "ok", "count", "size", "error", "trigger") if k in result}
    await db.desk_config.update_one(_KEY, {"$set": {"site_store.last": last}}, upsert=True)


async def publish_all(trigger: str = "manual") -> Dict[str, Any]:
    """Upload the current sanitized briefings. Never raises; the result says what happened."""
    result: Dict[str, Any] = {
        "at": datetime.now(timezone.utc).isoformat(), "ok": False, "count": 0, "size": 0, "error": "",
        "trigger": trigger,
    }
    storage = await storage_config()
    if not configured(storage):
        result["error"] = "Website storage isn't set up yet: add the bucket, endpoint and keys in Settings."
        await _record(result)
        return result
    async with _lock:
        try:
            payload = await build_payload()
            body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            await asyncio.to_thread(_put_sync, storage, object_key(storage["prefix"]), body)
            result.update(ok=True, count=len(payload["briefings"]), size=len(body))
        except Exception as exc:
            logger.exception("publishing briefings to website storage failed")
            result["error"] = backup._friendly(exc, "website")
    await _record(result)
    return result


async def publish_if_enabled(trigger: str = "scheduled") -> Dict[str, Any]:
    """Used by the daily run: a no-op ({skipped: True}) unless website storage publishing is on."""
    if not (await get_config())["enabled"]:
        return {"skipped": True, "ok": True}
    return await publish_all(trigger)


def _test_sync(storage: Dict[str, Any]) -> Dict[str, Any]:
    s3 = backup._client(storage)
    key = f"{storage['prefix']}/.connection-test" if storage["prefix"] else ".connection-test"
    s3.put_object(Bucket=storage["bucket"], Key=key, Body=b"ok")
    s3.head_object(Bucket=storage["bucket"], Key=key)
    s3.delete_object(Bucket=storage["bucket"], Key=key)
    return {"ok": True, "message": "Connected: wrote, read and deleted a test file in the website bucket."}


async def test_connection() -> Dict[str, Any]:
    storage = await storage_config()
    if not configured(storage):
        return {"ok": False, "message": "Enter the bucket, endpoint and keys first, then save."}
    try:
        return await asyncio.to_thread(_test_sync, storage)
    except Exception as exc:
        return {"ok": False, "message": backup._friendly(exc, "website")}
