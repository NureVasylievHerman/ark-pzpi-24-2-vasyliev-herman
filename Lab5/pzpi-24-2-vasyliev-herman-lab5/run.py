"""One local HTTPS deployment. Use --check for an unattended acceptance run."""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import ssl
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx
import uvicorn
from sim.demo_https import ROOT, Simulator, certificate, create_app, scenario, seed


def exercise(client, keys, pause):
    admin, planner, operator = "administrator", "planner", "operator"

    def request(method, path, role=None, body=None, expected=200):
        auth = (role, keys[role]) if role else None
        r = client.request(method, path, auth=auth, json=body)
        print(method, path, role or "-", r.status_code)
        assert r.status_code == expected, (path, r.status_code, r.text)
        return r.json()

    request("GET", "/me", expected=401)
    request("GET", "/users", operator, expected=403)
    request("POST", "/device/heartbeat", expected=401)
    keys["shift_user"] = secrets.token_urlsafe(16)
    user = request("POST", "/users", admin, dict(username="shift_user",
                   password=keys["shift_user"], role="Operator"), 201)
    path = "/users/" + str(user["id"])
    request("PATCH", path, admin, {"role": "Planner"})
    assert request("GET", "/me", "shift_user")["role"] == "Planner"
    request("PATCH", path, admin, {"active": False})
    request("GET", "/me", "shift_user", expected=401)
    request("PUT", "/settings", admin, {"stop_threshold_seconds": 3})
    assert request("GET", "/settings", admin)["stop_threshold_seconds"] == 3
    pause("Admin: GET /users, /settings, /audit?status=403")

    norm = request("POST", "/standards", planner, {"code": "T2", "seconds": 4}, 201)
    start = datetime.now(UTC) + timedelta(seconds=5)
    end = start + timedelta(seconds=16)
    plan = dict(cell_id=1, order_id=1, standard_id=norm["id"],
                starts_at=start.isoformat(), ends_at=end.isoformat(), target=5)
    shift = request("POST", "/shifts", planner, plan, 201)
    assert shift["id"] == 2 and shift["warning"]
    print(shift["warning"], "5 x 4 > 16")
    plan["target"] = 4
    assert request("PUT", "/shifts/2", planner, plan)["warning"] is None
    print("4 x 4 = 16, UTC:", start, end)
    time.sleep(max(0, start.timestamp() - time.time() + 0.1))
    sim = Simulator()
    try:
        for option in [f"api {client.base_url}", "device 1", "stable 30",
                       "interval 250", "retry 5", "heartbeat 10"]:
            assert sim.send("set " + option) == "ok"
            print("C++ set", option)
        assert sim.send("set retry 0") == "error"
        scenario(client, keys, sim, live=True, pause=pause)
    finally:
        sim.close()

    assert len(request("GET", "/passages?shift_id=2", operator)) == 2
    stop, = request("GET", "/stops?shift_id=2", operator)
    assert stop["vibration"] and stop["reason_id"] == 1
    assert request("GET", "/activity", admin)[0]["last_seen"]
    pause("Pending: GET /stops?shift_id=2 and /shifts/2/metrics")
    decisions = f"/stops/{stop['id']}/decisions"
    confirm = dict(action="confirm", reason_id=1)
    request("POST", decisions, planner, confirm, 403)
    request("POST", decisions, operator, confirm, 201)
    assert len(request("GET", decisions, operator)) == 1
    m = request("GET", "/shifts/2/metrics", planner)
    assert (m["target"], m["actual"], m["percent"], m["remaining"]) == (4, 2, 50, 2)
    assert m["downtime_seconds"] == 5 and not m["pending_ids"]
    print("Metrics:", m)
    time.sleep(max(0, end.timestamp() - time.time() + 0.1))
    archive = request("GET", f"/archive?cell_id=1&day={start.date()}", planner)
    assert [s["id"] for s in archive] == [2]
    summary = request("GET", "/shifts/2/summary", planner)
    assert summary["source"] == "local" and summary["groups"] == m["by_reason"]
    assert summary["groups"][0]["stop_ids"] == [stop["id"]]
    print(summary["text"])
    assert request("GET", "/audit?actor=planner&status=403", admin)
    print("Archive, summary, device activity and audit OK")


def deploy(folder, check):
    os.environ.pop("CELL_LLM_URL", None)
    db = folder / "cell.sqlite3"
    keys = seed(db)
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        crt, key = certificate(Path(tmp))
        sock.bind(("127.0.0.1", 0 if check else 8443))
        url = f"https://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(create_app(db), log_level="error",
                                ssl_certfile=crt, ssl_keyfile=key))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                time.sleep(0.01)
            assert server.started
            try:
                httpx.get(url + "/docs", trust_env=False)
            except httpx.ConnectError as exc:
                assert "CERTIFICATE_VERIFY_FAILED" in str(exc)
                print("TLS: untrusted certificate rejected")
            else:
                raise RuntimeError("Unexpected trust")
            with httpx.Client(base_url=url, trust_env=False,
                              verify=ssl.create_default_context(cafile=crt)) as client:
                html = client.get("/docs").raise_for_status().text
                for file in ("swagger-ui.css", "swagger-ui-bundle.js"):
                    assert "/static/" + file in html
                    client.get("/static/" + file).raise_for_status()
                assert "/shifts" in client.get("/openapi.json").json()["paths"]
                print("Verified HTTPS, Swagger assets and OpenAPI OK")
                if not check:
                    print(db, url + "/docs")
                    der = ssl.PEM_cert_to_DER_cert(Path(crt).read_text())
                    print("SHA256:", hashlib.sha256(der).hexdigest())
                    for login in ("administrator", "planner", "operator"):
                        print(login, keys[login])
                def pause(message):
                    print(message)
                    if not check:
                        input("Enter >> ")
                pause("Ready. Use Swagger for reading only during the scenario.")
                exercise(client, keys, pause)
                pause("PASS. Inspect Swagger. Enter stops the server.")
        finally:
            server.should_exit = True
            thread.join(10)
            assert not thread.is_alive()
    with sqlite3.connect(db) as con:
        for table, count in (("passages", 2), ("stops", 1)):
            sql = f"SELECT count(*) FROM {table} WHERE shift_id=2"
            assert con.execute(sql).fetchone()[0] == count
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
    con.close()
    print("SQLite reopened: 2 passages, 1 stop, integrity OK, foreign keys OK")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run without -O")
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    if parser.parse_args().check:
        with tempfile.TemporaryDirectory() as tmp:
            deploy(Path(tmp), True)
    else:
        folder = ROOT / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        folder.mkdir(parents=True)
        deploy(folder, False)
