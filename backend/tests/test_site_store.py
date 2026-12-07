"""Private website storage: sanitized briefings land in the bucket (S3 mocked with moto; fake DB)."""

import asyncio
import json
import os

import pytest

os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("SESSION_SECRET", "test-secret")

boto3 = pytest.importorskip("boto3")
from moto import mock_aws  # noqa: E402

from lib import backup, site_store  # noqa: E402

BUCKET = "wvedtalk-briefings"


def storage(**kw):
    base = {**backup.DEFAULTS, "bucket": BUCKET, "prefix": "briefings", "access_key_id": "k", "secret_access_key": "s"}
    base.update(kw)
    return base


class _FakeCursor:
    def __init__(self, docs):
        self.docs = docs

    def sort(self, *_a, **_k):
        self.docs = sorted(self.docs, key=lambda d: d["date"], reverse=True)
        return self

    async def to_list(self, _n):
        return [dict(d) for d in self.docs]


class _FakeBriefings:
    def __init__(self, docs):
        self.docs = docs

    def find(self, q):
        return _FakeCursor([d for d in self.docs if d.get("status") == q.get("status")])


DOCS = [
    {"_id": 1, "date": "2026-12-05", "status": "complete", "editor_note": "n",
     "stories": [{"id": "a", "headline": "H", "importance": 9, "podcast_potential": 8, "notes": "private",
                  "is_candidate": True, "what_happened": "W",
                  "sources": [{"title": "T", "url": "https://example.com/x"},
                              {"title": "U", "url": "https://example.com/y", "verified": False}]}]},
    {"_id": 2, "date": "2026-12-06", "status": "complete", "stories": []},
    {"_id": 3, "date": "2026-12-04", "status": "failed", "stories": []},
]


@pytest.fixture
def fake_db(monkeypatch):
    monkeypatch.setattr(site_store.db, "briefings", _FakeBriefings(DOCS), raising=False)


def test_payload_is_sanitized_complete_only_newest_first(fake_db):
    p = asyncio.run(site_store.build_payload())
    assert [b["date"] for b in p["briefings"]] == ["2026-12-06", "2026-12-05"]
    story = p["briefings"][1]["stories"][0]
    for private in ("importance", "podcast_potential", "notes", "is_candidate"):
        assert private not in story
    assert [s["url"] for s in story["sources"]] == ["https://example.com/x"]


@mock_aws
def test_upload_round_trip_and_key(fake_db):
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket=BUCKET)
    st = storage()
    body = json.dumps(asyncio.run(site_store.build_payload())).encode()
    site_store._put_sync(st, site_store.object_key(st["prefix"]), body)
    obj = s3.get_object(Bucket=BUCKET, Key="briefings/briefings.json")
    assert obj["ContentType"] == "application/json"
    assert json.loads(obj["Body"].read())["briefings"][0]["date"] == "2026-12-06"


@mock_aws
def test_connection_test_cleans_up_after_itself():
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket=BUCKET)
    assert site_store._test_sync(storage())["ok"]
    assert "Contents" not in s3.list_objects_v2(Bucket=BUCKET)


def test_object_key_with_and_without_prefix():
    assert site_store.object_key("briefings") == "briefings/briefings.json"
    assert site_store.object_key("") == "briefings.json"


def test_validation():
    assert site_store.validate_patch({"bucket": " wvedtalk-briefings ", "prefix": "/site/briefings/"}) == {
        "bucket": "wvedtalk-briefings", "prefix": "site/briefings"}
    with pytest.raises(ValueError):
        site_store.validate_patch({"bucket": "no spaces!"})
    with pytest.raises(ValueError):
        site_store.validate_patch({"prefix": "../etc"})


def test_publish_if_enabled_is_a_noop_when_off(monkeypatch):
    async def off():
        return {**site_store.DEFAULTS, "enabled": False}

    monkeypatch.setattr(site_store, "get_config", off)
    assert asyncio.run(site_store.publish_if_enabled()) == {"skipped": True, "ok": True}


def test_publish_without_keys_fails_cleanly_and_never_raises(monkeypatch):
    saved = {}

    async def st():
        return storage(access_key_id="", secret_access_key="")

    async def rec(result):
        saved.update(result)

    monkeypatch.setattr(site_store, "storage_config", st)
    monkeypatch.setattr(site_store, "_record", rec)
    res = asyncio.run(site_store.publish_all("scheduled"))
    assert res["ok"] is False and "isn't set up" in res["error"]
    assert saved["ok"] is False


@mock_aws
def test_publish_failure_is_reported_not_raised(fake_db, monkeypatch):
    # bucket does not exist -> NoSuchBucket -> friendly message, no exception, result recorded
    saved = {}

    async def st():
        return storage()

    async def rec(result):
        saved.update(result)

    monkeypatch.setattr(site_store, "storage_config", st)
    monkeypatch.setattr(site_store, "_record", rec)
    res = asyncio.run(site_store.publish_all("manual"))
    assert res["ok"] is False and "doesn't exist" in res["error"]
    assert saved["trigger"] == "manual"


@mock_aws
def test_publish_all_success_records_count(fake_db, monkeypatch):
    boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=BUCKET)
    saved = {}

    async def st():
        return storage()

    async def rec(result):
        saved.update(result)

    monkeypatch.setattr(site_store, "storage_config", st)
    monkeypatch.setattr(site_store, "_record", rec)
    res = asyncio.run(site_store.publish_all("scheduled"))
    assert res["ok"] and res["count"] == 2 and res["size"] > 0


def _with(monkeypatch, own, backup_cfg):
    async def raw():
        return own

    async def bk():
        return {**backup.DEFAULTS, **backup_cfg}

    monkeypatch.setattr(site_store, "_raw", raw)
    monkeypatch.setattr(backup, "get_config", bk)


def test_own_keys_and_endpoint_take_priority(monkeypatch):
    from lib import config_secrets

    _with(
        monkeypatch,
        {"bucket": "wvedtalk-briefings", "endpoint_url": "https://acct.r2.cloudflarestorage.com",
         "access_key_id": config_secrets.enc("OWNKEY"), "secret_access_key": config_secrets.enc("OWNSECRET")},
        {"endpoint_url": "https://other.example.com", "access_key_id": "BK", "secret_access_key": "BS", "region": "us-west-2"},
    )
    st = asyncio.run(site_store.storage_config())
    assert (st["access_key_id"], st["secret_access_key"]) == ("OWNKEY", "OWNSECRET")
    assert st["endpoint_url"] == "https://acct.r2.cloudflarestorage.com"
    assert st["region"] == "" and st["addressing_style"] == "path"  # not inherited from Backups
    assert st["bucket"] == "wvedtalk-briefings"


def test_blank_own_values_fall_back_to_backup_connection(monkeypatch):
    _with(
        monkeypatch,
        {"bucket": "wvedtalk-briefings"},
        {"endpoint_url": "https://acct.r2.cloudflarestorage.com", "access_key_id": "BK", "secret_access_key": "BS", "region": "auto"},
    )
    st = asyncio.run(site_store.storage_config())
    assert (st["access_key_id"], st["secret_access_key"], st["endpoint_url"]) == ("BK", "BS", "https://acct.r2.cloudflarestorage.com")
    pc = asyncio.run(site_store.public_config())
    assert pc["using_backup_keys"] is True and pc["credentials_ready"] is True


def test_public_config_never_returns_the_secret(monkeypatch):
    from lib import config_secrets

    _with(monkeypatch, {"bucket": "wvedtalk-briefings", "access_key_id": config_secrets.enc("AKIAEXAMPLE1234"),
                        "secret_access_key": config_secrets.enc("SUPERSECRETVALUE")}, {})
    pc = asyncio.run(site_store.public_config())
    assert "SUPERSECRETVALUE" not in json.dumps(pc) and "AKIAEXAMPLE1234" not in json.dumps(pc)
    assert pc["access_key_id_mask"].endswith("1234") and pc["secret_access_key_set"] is True
    assert pc["using_backup_keys"] is False


def test_save_encrypts_keys_and_ignores_blanks(monkeypatch):
    calls = []

    class _Cfg:
        async def update_one(self, q, u, upsert=False):
            calls.append(u["$set"])

    monkeypatch.setattr(site_store.db, "desk_config", _Cfg(), raising=False)
    asyncio.run(site_store.save_config({"bucket": "wvedtalk-briefings", "access_key_id": " AKIA1 ", "secret_access_key": ""}))
    sets = calls[0]
    assert sets["site_store.bucket"] == "wvedtalk-briefings"
    assert sets["site_store.access_key_id"] != "AKIA1" and "site_store.secret_access_key" not in sets


def test_endpoint_validation():
    assert site_store.validate_patch({"endpoint_url": "https://a.r2.cloudflarestorage.com/"}) == {"endpoint_url": "https://a.r2.cloudflarestorage.com"}
    with pytest.raises(ValueError):
        site_store.validate_patch({"endpoint_url": "ftp://nope"})
