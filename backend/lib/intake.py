"""Public intake queue: newsletter sign-ups, story tips and unsubscribe requests.

The public website can't call the desk (the desk is not reachable from the internet). Its Cloudflare
Pages Functions append each request to a D1 table, `intake_queue`, and this poller reads it with
OUTBOUND calls to Cloudflare's D1 HTTP API, applies each item, and marks it processed. Items wait in
the queue while the desk is offline. Config lives in desk_config.intake; the API token is encrypted.

Queue row: id, kind (subscribe | story_tip | unsubscribe), payload (JSON), ip_hash, created_at,
processed_at. Unsubscribe items carry the emailed HMAC token, which is verified HERE (the site never
holds the secret); a bad token is ignored.
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import httpx

from lib import auth, backup, config_secrets, site_store
from lib.db import db

logger = logging.getLogger(__name__)

_KEY = {"key": "singleton"}
DEFAULTS: Dict[str, Any] = {"enabled": False, "account_id": "", "database_id": "", "api_token": ""}
BATCH = 100
POLL_SECONDS = 60
KEEP_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_lock = asyncio.Lock()


class IntakeError(Exception):
    """A readable problem talking to D1."""


# ---------------------------------------------------------------- config

async def _raw() -> Dict[str, Any]:
    doc = await db.desk_config.find_one(_KEY, {"_id": 0, "intake": 1}) or {}
    return doc.get("intake") or {}


async def get_config() -> Dict[str, Any]:
    raw = await _raw()
    cfg = {**DEFAULTS, **{k: v for k, v in raw.items() if k in DEFAULTS}}
    cfg["api_token"] = config_secrets.dec(raw.get("api_token", ""))
    return cfg


async def _account_from_storage() -> str:
    """Default the Cloudflare account ID from the R2 endpoint already saved for briefings/backups."""
    try:
        st = await site_store.storage_config()
    except Exception:
        return ""
    m = re.match(r"^https://([0-9a-f]{32})\.r2\.cloudflarestorage\.com$", st.get("endpoint_url") or "")
    return m.group(1) if m else ""


async def effective_config() -> Dict[str, Any]:
    c = await get_config()
    if not c["account_id"]:
        c["account_id"] = await _account_from_storage()
    return c


def is_ready(c: Dict[str, Any]) -> bool:
    return bool(c["account_id"] and c["database_id"] and c["api_token"])


def validate_patch(patch: Dict[str, Any]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    if "enabled" in patch:
        out["enabled"] = bool(patch["enabled"])
    for k, label in (("account_id", "account ID"), ("database_id", "database ID")):
        if k in patch:
            v = str(patch[k] or "").strip()
            if v and not _ID_RE.match(v):
                raise ValueError(f"That doesn't look like a valid Cloudflare {label}")
            out[k] = v
    return out


async def save_config(patch: Dict[str, Any]) -> None:
    sets = {f"intake.{k}": v for k, v in validate_patch({k: v for k, v in patch.items() if k != "api_token"}).items()}
    token = str(patch.get("api_token") or "").strip()
    if token:
        sets["intake.api_token"] = config_secrets.enc(token)
    if sets:
        await db.desk_config.update_one(_KEY, {"$set": sets}, upsert=True)


async def public_config() -> Dict[str, Any]:
    c = await get_config()
    eff = await effective_config()
    raw = await _raw()
    return {
        "enabled": c["enabled"],
        "account_id": c["account_id"],
        "account_id_effective": eff["account_id"],
        "database_id": c["database_id"],
        "api_token_set": bool(c["api_token"]),
        "ready": is_ready(eff),
        "last": raw.get("last"),
    }


# ---------------------------------------------------------------- D1 HTTP API

async def d1_query(cfg: Dict[str, Any], sql: str, params: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
    url = (
        f"https://api.cloudflare.com/client/v4/accounts/{cfg['account_id']}"
        f"/d1/database/{cfg['database_id']}/query"
    )
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            r = await client.post(
                url,
                headers={"Authorization": f"Bearer {cfg['api_token']}"},
                json={"sql": sql, "params": params or []},
            )
    except httpx.HTTPError as exc:
        raise IntakeError(f"Couldn't reach Cloudflare ({type(exc).__name__})") from exc
    if r.status_code in (401, 403):
        raise IntakeError("Cloudflare rejected the API token (it needs D1 Edit permission for this account)")
    if r.status_code == 404:
        raise IntakeError("Cloudflare couldn't find that account or database ID")
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code >= 400 or not body.get("success"):
        errs = body.get("errors") or []
        msg = (errs[0].get("message") if errs and isinstance(errs[0], dict) else "") or f"HTTP {r.status_code}"
        raise IntakeError(f"D1 error: {msg}")
    results = body.get("result") or []
    return (results[0].get("results") if results else []) or []


# ---------------------------------------------------------------- applying items

async def _apply(kind: str, payload: Dict[str, Any]) -> str:
    """Apply one queue item. Returns 'ok' or 'ignored'. Transient DB errors propagate (item retried)."""
    from routers import public  # lazy: the router module imports a lot

    email = str(payload.get("email") or "").strip().lower()
    if not EMAIL_RE.match(email):
        return "ignored"
    if kind == "subscribe":
        await public._persist_subscriber(email)
        return "ok"
    if kind == "unsubscribe":
        if not auth.verify_unsub_token(email, str(payload.get("token") or "")):
            return "ignored"
        await db.subscribers.update_one({"email": email}, {"$set": {"active": False}})
        return "ok"
    if kind == "story_tip":
        url = str(payload.get("url") or "").strip()
        name = str(payload.get("name") or "").strip()
        if not public._valid_story_url(url) or not name:
            return "ignored"
        if await db.submissions.find_one({"url": url[:2000], "email": email}):
            return "ok"  # already imported (e.g. the processed mark failed last time)
        await public._persist_submission(url, name, email, await public._fetch_title(url))
        await public._persist_subscriber(email)
        return "ok"
    return "ignored"


async def _record(result: Dict[str, Any]) -> None:
    await db.desk_config.update_one(_KEY, {"$set": {"intake.last": result}}, upsert=True)


async def poll_once(trigger: str = "scheduled") -> Dict[str, Any]:
    """Import up to BATCH waiting items. Never raises; records the outcome in desk_config."""
    result: Dict[str, Any] = {
        "at": datetime.now(timezone.utc).isoformat(), "ok": True, "trigger": trigger,
        "imported": 0, "ignored": 0, "waiting": 0, "error": "",
    }
    async with _lock:
        try:
            cfg = await effective_config()
            if not is_ready(cfg):
                raise IntakeError("Enter the account ID, database ID and API token first")
            rows = await d1_query(
                cfg,
                "SELECT id, kind, payload FROM intake_queue WHERE processed_at IS NULL ORDER BY id LIMIT ?1",
                [BATCH],
            )
            done: List[int] = []
            try:
                for row in rows:
                    try:
                        payload = json.loads(row["payload"])
                        if not isinstance(payload, dict):
                            raise ValueError("payload is not an object")
                        outcome = await _apply(str(row["kind"]), payload)
                    except ValueError:
                        outcome = "ignored"
                    result["imported" if outcome == "ok" else "ignored"] += 1
                    done.append(int(row["id"]))
            finally:
                # Mark whatever was applied, even if a later item raised, so nothing is imported twice.
                if done:
                    now = datetime.now(timezone.utc).isoformat()
                    marks = ",".join(f"?{i + 2}" for i in range(len(done)))
                    await d1_query(cfg, f"UPDATE intake_queue SET processed_at = ?1 WHERE id IN ({marks})", [now, *done])
            left = await d1_query(cfg, "SELECT COUNT(*) AS n FROM intake_queue WHERE processed_at IS NULL")
            result["waiting"] = int((left[0] or {}).get("n", 0)) if left else 0
            cutoff = (datetime.now(timezone.utc) - timedelta(days=KEEP_DAYS)).isoformat()
            await d1_query(cfg, "DELETE FROM intake_queue WHERE processed_at IS NOT NULL AND processed_at < ?1", [cutoff])
        except IntakeError as exc:
            result.update(ok=False, error=str(exc))
        except Exception:
            logger.exception("intake poll failed")
            result.update(ok=False, error="Import failed; details are in the server log")
        await _record(result)
    return result


async def test_connection() -> Dict[str, Any]:
    cfg = await effective_config()
    if not is_ready(cfg):
        return {"ok": False, "message": "Enter the account ID, database ID and API token first"}
    try:
        rows = await d1_query(cfg, "SELECT COUNT(*) AS n FROM intake_queue WHERE processed_at IS NULL")
    except IntakeError as exc:
        msg = str(exc)
        if "no such table" in msg.lower():
            msg = "Connected, but the intake_queue table doesn't exist yet. Run the schema SQL from the website README."
        return {"ok": False, "message": msg}
    n = int((rows[0] or {}).get("n", 0)) if rows else 0
    return {"ok": True, "message": f"Connected. {n} item{'' if n == 1 else 's'} waiting in the queue."}


async def scheduler_loop() -> None:
    """Poll the queue about once a minute while enabled."""
    while True:
        try:
            cfg = await effective_config()
            if cfg["enabled"] and is_ready(cfg):
                await poll_once("scheduled")
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("intake scheduler loop error")
        await asyncio.sleep(POLL_SECONDS)
