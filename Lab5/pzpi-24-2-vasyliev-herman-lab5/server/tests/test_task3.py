import json
import secrets
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.main import catalogs
from app import summary
from app.schemas import Totals, ReasonTotal


def login(api, credentials, name):
    api.auth = (name, credentials[name])


def decision(api, key, reason=None):
    data = {"action": "confirm", "reason_id": reason} if reason else {"action": "dismiss"}
    return api.post(f"/stops/{key}/decisions", json=data)


def add_stop(api, minute, end):
    return api.post("/stops", json={
        "shift_id": 1, "starts_at": f"2025-01-02T10:{minute}:00Z",
        "ends_at": f"2025-01-02T10:{end}:00Z", "vibration": True})


def test_capacity_archive_and_late_data(api):
    plan = catalogs[-1][-1]
    result = api.post("/shifts", json=plan | {"target": 241})
    assert result.status_code == 201 and result.json()["warning"]
    assert api.put("/shifts/2", json=plan).json()["warning"] is None
    assert len(api.get("/archive?cell_id=1&day=2025-01-02").json()) == 1
    assert not api.get("/archive?cell_id=2").json()
    assert not api.get("/archive?day=2025-01-03").json()
    assert api.get("/shifts/2/summary").status_code == 409
    url = "/shifts/1/metrics"
    before = api.get(url).json()
    assert (before["actual"], before["percent"], before["remaining"]) == (2, 0.83, 238)
    data = {"device_id": 1, "event_id": "late", "observed_at": "2025-01-02T08:30:00Z"}
    assert api.post("/passages", json=data).status_code == 201
    assert api.post("/passages", json=data).status_code == 200
    assert api.get(url).json()["percent"] == 1.25


def test_over_target(api, database):
    # Synthetic boundary fixture independent of the public edit restrictions.
    with sqlite3.connect(database) as db:
        db.execute("UPDATE shifts SET target=1 WHERE id=1")
    totals = api.get("/shifts/1/metrics").json()
    assert totals["percent"] == 200 and totals["remaining"] == 0
    assert api.get("/shifts/1/summary").json()["source"] == "none"


def test_history_overlap_and_reclassification(api, credentials):
    login(api, credentials, "administrator")
    assert api.post("/reasons", json={"code": "R2", "name": "Заміна"}).status_code == 201
    login(api, credentials, "operator")
    assert add_stop(api, "10", "13").status_code == 201
    assert add_stop(api, "15", "20").status_code == 201
    assert decision(api, 1, 1).status_code == 201
    assert decision(api, 2, 1).status_code == 409
    assert decision(api, 3, 1).status_code == 201
    totals = api.get("/shifts/1/metrics").json()
    assert totals["by_reason"][0]["seconds"] == 1020
    assert totals["pending_ids"] == [2]
    assert decision(api, 1, 2).status_code == 201
    assert len(api.get("/shifts/1/metrics").json()["by_reason"]) == 2
    assert decision(api, 1).status_code == 201
    assert decision(api, 2, 1).status_code == 201
    rows = api.get("/stops/1/decisions").json()
    assert [r["reason_id"] for r in rows] == [1, 2, None]
    assert all(r["user_id"] and r["decided_at"] for r in rows)
    assert api.get("/shifts/1/metrics").json()["downtime_seconds"] == 480
    login(api, credentials, "administrator")
    assert api.delete("/reasons/2").status_code == 409


def test_summary_uses_current_evidence(api, credentials):
    url = "/shifts/1/summary"
    assert api.get(url).json()["source"] == "none"
    login(api, credentials, "operator")
    assert decision(api, 1, 999).status_code == 404
    assert api.post("/stops/1/decisions", json={"action": "confirm"}).status_code == 422
    assert decision(api, 1, 1).status_code == 201
    login(api, credentials, "planner")
    data = api.get(url).json()
    assert data["source"] == "local" and data["groups"][0]["stop_ids"] == [1]
    login(api, credentials, "operator")
    assert decision(api, 1).status_code == 201
    login(api, credentials, "planner")
    assert api.get(url).json()["groups"] == []


def test_roles_and_credentials(api, credentials):
    assert api.get("/me", auth=None).status_code == 401
    assert api.get("/me", auth=("planner", "invalid")).status_code == 401
    assert decision(api, 1, 1).status_code == 403
    assert api.get("/audit").status_code == 403
    login(api, credentials, "operator")
    assert api.patch("/users/3", json={"role": "Administrator"}).status_code == 403
    assert api.post("/orders", json={"code": "Z", "name": "X"}).status_code == 403
    assert api.get("/shifts/1/summary").status_code == 403
    assert api.get("/me").json()["role"] == "Operator"


def test_accounts_audit_and_secrets(api, credentials, database):
    login(api, credentials, "administrator")
    password = secrets.token_urlsafe(16)
    data = {"username": "worker", "role": "Operator", "password": password}
    reply = api.post("/users", json=data)
    assert reply.status_code == 201 and "password" not in reply.text
    user_id = reply.json()["id"]
    url = f"/users/{user_id}"
    assert api.post("/users", json=data).status_code == 409
    bad = api.patch(url, json={"password": "short123"})
    assert bad.status_code == 422 and "short123" not in bad.text
    assert api.patch("/users/1", json={"active": False}).status_code == 409
    assert api.patch(url, json={"role": "Planner"}).json()["role"] == "Planner"
    assert api.get("/me", auth=("worker", password)).json()["role"] == "Planner"
    assert api.patch(url, json={"active": False}).status_code == 200
    assert api.get("/me", auth=("worker", password)).status_code == 401
    new = secrets.token_urlsafe(16)
    assert api.patch(url, json={"active": True, "password": new}).status_code == 200
    assert api.get("/me", auth=("worker", password)).status_code == 401
    assert api.get("/me", auth=("worker", new)).status_code == 200
    audit = api.get("/audit", params={"actor": "administrator", "status": 409,
                                      "action": "PATCH /users/{key}"}).json()
    assert len(audit) == 1 and audit[0]["target_id"] == 1
    assert not api.get("/audit?day=2000-01-01").json()
    assert "password" not in api.get("/users").text
    assert all(x.encode() not in database.read_bytes() for x in [password, new, *credentials.values()])


def test_device_access_and_settings(api, credentials):
    login(api, credentials, "administrator")
    assert api.get("/activity").json()[0]["last_seen"] is None
    assert api.put("/settings", json={"stop_threshold_seconds": 0}).status_code == 422
    assert api.put("/settings", json={"stop_threshold_seconds": 90}).status_code == 200
    assert api.post("/device/heartbeat").json()["stop_threshold_seconds"] == 90
    assert api.get("/activity").json()[0]["last_seen"]
    token = api.post("/devices/1/rotate-key").json()["device_key"]
    assert api.post("/device/heartbeat").status_code == 401
    api.headers["X-Device-Key"] = token
    assert api.post("/device/heartbeat", auth=None).status_code == 200
    assert api.post("/device/heartbeat", headers={"X-Device-Key": ""}).status_code == 401
    assert api.get("/users", auth=None).status_code == 401
    assert token not in api.get("/audit").text


def test_wrong_cell(api, credentials):
    login(api, credentials, "planner")
    assert api.post("/cells", json={"code":"C2", "name":"Test"}).status_code == 201
    login(api, credentials, "administrator")
    assert api.post("/devices", json={"code":"D2", "cell_id":2}).status_code == 201
    api.headers["X-Device-Key"] = api.post("/devices/2/rotate-key").json()["device_key"]
    assert add_stop(api, "20", "25").status_code == 403


def test_local_mock_http_model(api, credentials, monkeypatch):
    received = []

    class MockChat(BaseHTTPRequestHandler):
        def do_POST(self):
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            received.append(json.loads(data["messages"][1]["content"]))
            self.send_response(200)
            self.end_headers()
            content = json.dumps({"groups": [[1]]})
            self.wfile.write(json.dumps({"choices": [{"message": {"content": content}}]}).encode())

    login(api, credentials, "operator")
    assert decision(api, 1, 1).status_code == 201
    assert add_stop(api, "20", "25").status_code == 201
    login(api, credentials, "planner")
    with HTTPServer(("127.0.0.1", 0), MockChat) as stub:
        monkeypatch.setenv("CELL_LLM_URL", f"http://127.0.0.1:{stub.server_port}/chat")
        stub.timeout = 4
        worker = threading.Thread(target=stub.handle_request)
        worker.start()
        response = api.get("/shifts/1/summary").json()
        worker.join(timeout=5)
        assert response["source"] == "llm"
        assert received == [[{"id": 1, "code": "R1", "seconds": 720}]]
    assert api.get("/shifts/1/summary").json()["source"] == "local"


@pytest.mark.parametrize("groups", [[[999]], [[1], [1]], [], [[1, 1]], [[1], [2]]])
def test_bad_ranking(groups, monkeypatch):
    monkeypatch.setenv("CELL_LLM_URL", "mock")
    monkeypatch.setattr(summary, "request_order", lambda *_: groups)
    totals = Totals(shift_id=1, target=3, actual=2, percent=66.67, remaining=1,
                    pending_ids=[], dismissed_ids=[], downtime_seconds=720,
                    by_reason=[ReasonTotal(code="R1", name="Test", seconds=720, stop_ids=[1])])
    result = summary.summarize(totals, [{"id": 1, "code": "R1", "seconds": 720}])
    assert result.source == "local" and result.groups == totals.by_reason
