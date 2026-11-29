"""Invite lifecycle: expiry, max uses, revocation, and legacy fallback."""
import os
import tempfile

os.environ.setdefault("SECRET_KEY", "invite-test-secret-0123456789")
_tmpdir = tempfile.mkdtemp(prefix="quetzal-invite-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/invite.db"

import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _reg(client, name):
    r = client.post("/api/auth/register", json={
        "username": name, "email": f"{name}@example.test", "password": "invitepass1",
    })
    assert r.status_code == 201, r.text
    return r.json()


def _auth(u):
    return {"Authorization": f"Bearer {u['access_token']}"}


def _server(client, owner):
    r = client.post("/api/servers", json={"name": "Invite Guild"}, headers=_auth(owner))
    assert r.status_code == 201, r.text
    return r.json()


def test_managed_invite_lifecycle(client):
    owner = _reg(client, "invowner")
    joiner = _reg(client, "invjoiner")
    outsider = _reg(client, "invoutsider")
    srv = _server(client, owner)
    sid = srv["id"]

    # Only owner can create
    r = client.post(f"/api/servers/{sid}/invites", json={"max_uses": 1}, headers=_auth(joiner))
    assert r.status_code == 403, r.text

    r = client.post(
        f"/api/servers/{sid}/invites",
        json={"expires_in_hours": 24, "max_uses": 1},
        headers=_auth(owner),
    )
    assert r.status_code == 201, r.text
    inv = r.json()
    code = inv["code"]
    assert inv["max_uses"] == 1 and inv["uses"] == 0 and inv["expires_at"]

    # Joiner uses it
    r = client.post(f"/api/servers/join/{code}", headers=_auth(joiner))
    assert r.status_code == 200, r.text

    # Second person is refused (max uses reached)
    r = client.post(f"/api/servers/join/{code}", headers=_auth(outsider))
    assert r.status_code == 410, r.text

    # Revoke a fresh invite; it stops working immediately
    r = client.post(f"/api/servers/{sid}/invites", json={}, headers=_auth(owner))
    code2 = r.json()["code"]
    r = client.delete(f"/api/servers/invites/{code2}", headers=_auth(owner))
    assert r.status_code == 204, r.text
    r = client.post(f"/api/servers/join/{code2}", headers=_auth(outsider))
    assert r.status_code == 410, r.text

    # Legacy permanent code still works (no regression)
    r = client.post(f"/api/servers/join/{srv['invite_code']}", headers=_auth(outsider))
    assert r.status_code == 200, r.text
