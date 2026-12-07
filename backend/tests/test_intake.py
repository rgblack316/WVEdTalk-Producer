"""Intake queue poller: D1 HTTP calls stubbed; fake in-memory Mongo collections."""

import asyncio
import json
import os

import pytest

os.environ.setdefault("DB_NAME", "test_db")
os.environ.setdefault("MONGO_URL", "mongodb://localhost:27017")
os.environ.setdefault("SESSION_SECRET", "test-secret")

from lib import auth, intake  # noqa: E402
from routers import public  # noqa: E402

CFG = {"account_id": "a" * 32, "database_id": "d" * 36, "api_token": "tok", "enabled": True}


class FakeColl:
    def __init__(self):
        self.docs = []

    async def find_one(self, q, *_a):
        for d in self.docs:
            if all(d.get(k) == v for k, v in q.items()):
                return d
        return None

    async def insert_one(self, d):
        self.docs.append(dict(d))

    async def update_one(self, q, upd, upsert=False):
        d = await self.find_one(q)
        if d is None and upsert:
            d = dict(q)
            self.docs.append(d)
        if d is not None:
            for k, v in upd.get("$set", {}).items():
                d[k] = v


class FakeD1:
    """Records SQL and serves a canned queue."""

    def __init__(self, rows):
        self.rows = rows
        self.marked = []
        self.calls = []

    async def __call__(self, cfg, sql, params=None):
        self.calls.append(sql)
        if sql.startswith("SELECT id"):
            return [r for r in self.rows if r["id"] not in self.marked][: params[0]]
        if sql.startswith("UPDATE"):
            self.marked.extend(params[1:])
            return []
        if sql.startswith("SELECT COUNT"):
            return [{"n": len([r for r in self.rows if r["id"] not in self.marked])}]
        return []


@pytest.fixture
def env(monkeypatch):
    subs, subm, cfgs = FakeColl(), FakeColl(), FakeColl()
    for name, coll in (("subscribers", subs), ("submissions", subm), ("desk_config", cfgs)):
        monkeypatch.setattr(intake.db, name, coll, raising=False)
    monkeypatch.setattr(public.db, "subscribers", subs, raising=False)
    monkeypatch.setattr(public.db, "submissions", subm, raising=False)

    async def cfg():
        return dict(CFG)

    async def no_title(_u):
        return "Title"

    monkeypatch.setattr(intake, "effective_config", cfg)
    monkeypatch.setattr(public, "_fetch_title", no_title)
    return subs, subm, cfgs


def row(i, kind, **payload):
    return {"id": i, "kind": kind, "payload": json.dumps(payload)}


def run(coro):
    return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(coro)


def test_imports_all_kinds_and_marks_processed(env, monkeypatch):
    subs, subm, cfgs = env
    good = auth.make_unsub_token("old@example.com")
    subs.docs.append({"email": "old@example.com", "active": True})
    d1 = FakeD1([
        row(1, "subscribe", email="New@Example.com"),
        row(2, "story_tip", url="https://example.com/a", name="Pat", email="pat@example.com"),
        row(3, "unsubscribe", email="old@example.com", token=good),
    ])
    monkeypatch.setattr(intake, "d1_query", d1)
    r = run(intake.poll_once("manual"))
    assert r["ok"] and r["imported"] == 3 and r["waiting"] == 0
    assert d1.marked == [1, 2, 3]
    emails = {d["email"]: d for d in subs.docs}
    assert emails["new@example.com"]["active"] is True
    assert emails["pat@example.com"]["active"] is True  # a tip subscribes the sender
    assert emails["old@example.com"]["active"] is False
    assert subm.docs[0]["url"] == "https://example.com/a" and subm.docs[0]["title"] == "Title"
    assert cfgs.docs[0]["intake.last"]["imported"] == 3


def test_bad_unsubscribe_token_and_junk_are_ignored_but_cleared(env, monkeypatch):
    subs, _subm, _c = env
    subs.docs.append({"email": "keep@example.com", "active": True})
    d1 = FakeD1([
        row(1, "unsubscribe", email="keep@example.com", token="forged"),
        row(2, "subscribe", email="not-an-email"),
        row(3, "story_tip", url="javascript:x", name="x", email="x@example.com"),
        {"id": 4, "kind": "subscribe", "payload": "{not json"},
        row(5, "mystery", email="a@b.co"),
    ])
    monkeypatch.setattr(intake, "d1_query", d1)
    r = run(intake.poll_once("manual"))
    assert r["ok"] and r["imported"] == 0 and r["ignored"] == 5
    assert d1.marked == [1, 2, 3, 4, 5]
    assert subs.docs[0]["active"] is True


def test_story_tip_not_duplicated_on_reimport(env, monkeypatch):
    _s, subm, _c = env
    tip = row(1, "story_tip", url="https://example.com/a", name="Pat", email="pat@example.com")
    monkeypatch.setattr(intake, "d1_query", FakeD1([tip]))
    run(intake.poll_once("manual"))
    monkeypatch.setattr(intake, "d1_query", FakeD1([tip]))
    run(intake.poll_once("manual"))
    assert len(subm.docs) == 1


def test_transient_failure_keeps_the_item_queued(env, monkeypatch):
    d1 = FakeD1([row(1, "subscribe", email="a@b.co"), row(2, "subscribe", email="c@d.co")])
    monkeypatch.setattr(intake, "d1_query", d1)
    calls = {"n": 0}
    orig = public._persist_subscriber

    async def flaky(email):
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("mongo down")
        await orig(email)

    monkeypatch.setattr(public, "_persist_subscriber", flaky)
    r = run(intake.poll_once("manual"))
    assert not r["ok"]
    assert d1.marked == [1], "only the applied item is marked; the failed one stays queued"


def test_d1_errors_are_readable(monkeypatch):
    class R:
        def __init__(self, status, body):
            self.status_code, self._b = status, body

        def json(self):
            return self._b

    class C:
        def __init__(self, resp):
            self.resp = resp

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, *a, **k):
            return self.resp

    for status, body, text in [
        (403, {}, "D1 Edit"),
        (404, {}, "account or database ID"),
        (400, {"success": False, "errors": [{"message": "no such table: intake_queue"}]}, "no such table"),
    ]:
        monkeypatch.setattr(intake.httpx, "AsyncClient", lambda **k: C(R(status, body)))
        with pytest.raises(intake.IntakeError, match=text):
            run(intake.d1_query(CFG, "SELECT 1"))
    monkeypatch.setattr(intake.httpx, "AsyncClient", lambda **k: C(R(200, {"success": True, "result": [{"results": [{"n": 2}]}]})))
    assert run(intake.d1_query(CFG, "SELECT 1")) == [{"n": 2}]


def test_config_validation_and_account_default():
    with pytest.raises(ValueError):
        intake.validate_patch({"database_id": "bad id!"})
    assert intake.validate_patch({"enabled": 1, "account_id": " " + "a" * 32 + " "}) == {"enabled": True, "account_id": "a" * 32}
