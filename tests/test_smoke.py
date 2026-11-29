"""End-to-end smoke test for Quetzalcoatl's core API.

Run: cd backend && SECRET_KEY=<test-secret> .venv/bin/python -m pytest ../tests/test_smoke.py -q

Uses an isolated temp SQLite DB so the real database is untouched.
"""
import os
import tempfile

os.environ.setdefault("SECRET_KEY", "smoke-test-only-not-a-real-secret-0123456789")
_tmpdir = tempfile.mkdtemp(prefix="quetzal-smoke-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/smoke.db"

import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture(scope="module")
def client():
    # Entering the context manager fires FastAPI startup, which calls init_db()
    with TestClient(app) as c:
        yield c


def _register(client, username):
    r = client.post("/api/auth/register", json={
        "username": username,
        "email": f"{username}@example.test",
        "password": "smokepass123",
        "display_name": username.title(),
    })
    assert r.status_code == 201, r.text
    return r.json()


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200, r.text


def test_register_and_me(client):
    u = _register(client, "smokealice")
    assert u["username"] == "smokealice"
    r = client.get("/api/auth/me", headers=_auth(u["access_token"]))
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "smokealice"


def test_login(client):
    _register(client, "smokebob")
    r = client.post("/api/auth/login", data={
        "username": "smokebob", "password": "smokepass123",
    })
    assert r.status_code == 200, r.text
    assert r.json()["username"] == "smokebob"


def test_login_wrong_password(client):
    _register(client, "smokecara")
    r = client.post("/api/auth/login", data={
        "username": "smokecara", "password": "wrongpassword",
    })
    assert r.status_code == 401, r.text


def test_server_channel_message(client):
    alice = _register(client, "smokedave")
    h = _auth(alice["access_token"])
    r = client.post("/api/servers", json={"name": "Smoke Guild"}, headers=h)
    assert r.status_code in (200, 201), r.text
    sid = r.json()["id"]

    r = client.get(f"/api/servers/{sid}/channels", headers=h)
    assert r.status_code == 200, r.text
    channels = r.json()
    assert channels, "server should have a default channel"
    cid = channels[0]["id"]

    r = client.post(f"/api/channels/{cid}/messages", json={"content": "hello smoke"}, headers=h)
    assert r.status_code in (200, 201), r.text
    assert r.json()["content"] == "hello smoke"

    r = client.get(f"/api/channels/{cid}/messages", headers=h)
    assert r.status_code == 200, r.text
    assert any(m["content"] == "hello smoke" for m in r.json())


def test_direct_message(client):
    a = _register(client, "smokeeve")
    b = _register(client, "smokefrank")
    ha, hb = _auth(a["access_token"]), _auth(b["access_token"])

    r = client.post("/api/dms/conversations", json={"user_ids": [b["user_id"]]}, headers=ha)
    assert r.status_code in (200, 201), r.text
    cid = r.json()["id"]

    r = client.post(f"/api/dms/conversations/{cid}/messages", json={"content": "private hi"}, headers=ha)
    assert r.status_code in (200, 201), r.text

    r = client.get(f"/api/dms/conversations/{cid}/messages", headers=hb)
    assert r.status_code == 200, r.text
    assert any(m["content"] == "private hi" for m in r.json()), r.text


def test_unauthenticated_rejected(client):
    r = client.get("/api/dms/conversations")
    assert r.status_code in (401, 403), r.text
