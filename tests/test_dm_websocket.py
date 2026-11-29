"""Regression test: a DM sent over REST must reach a connected WebSocket.

This catches the asyncio.ensure_future() bug where broadcasts from sync endpoints
were silently dropped because no event loop was running in that thread.
"""
import os
import tempfile

os.environ.setdefault("SECRET_KEY", "ws-test-only-not-a-real-secret-0123456789")
_tmpdir = tempfile.mkdtemp(prefix="quetzal-ws-")
os.environ["DATABASE_URL"] = f"sqlite:///{_tmpdir}/ws.db"

import pytest
from fastapi.testclient import TestClient
from main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _register(client, username):
    r = client.post("/api/auth/register", json={
        "username": username,
        "email": f"{username}@example.test",
        "password": "wspass12345",
    })
    assert r.status_code == 201, r.text
    return r.json()


def test_dm_broadcast_reaches_websocket(client):
    a = _register(client, "wsalice")
    b = _register(client, "wsbob")

    # Connect bob's WebSocket. This also captures the running loop in the manager.
    # Note: broadcast_presence() deliberately skips the connecting user, so bob
    # receives no presence event here. The next socket message should be our DM.
    with client.websocket_connect(f"/ws?token={b['access_token']}") as ws:
        # Alice creates a conversation with bob and sends a DM over plain REST.
        ha = {"Authorization": f"Bearer {a['access_token']}"}
        r = client.post("/api/dms/conversations", json={"user_ids": [b["user_id"]]}, headers=ha)
        assert r.status_code in (200, 201), r.text
        cid = r.json()["id"]

        r = client.post(
            f"/api/dms/conversations/{cid}/messages",
            json={"content": "realtime hello"},
            headers=ha,
        )
        assert r.status_code in (200, 201), r.text

        # Bob's socket must receive the DM event.
        msg = ws.receive_json()
        assert msg.get("type") == "dm", msg
        assert msg.get("content") == "realtime hello", msg
