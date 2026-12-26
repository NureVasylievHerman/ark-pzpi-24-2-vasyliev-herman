"""Launch a disposable HTTPS server, feed raw inputs to the native C++ process."""
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from datetime import UTC, datetime, timedelta

import httpx
import uvicorn
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from app.database import connect
from app.main import create_app
from app.models import Settings, Shift
from demo import seed


class Simulator:
    def __init__(self):
        self.p = subprocess.Popen([str(ROOT / "sim/cell.exe")], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True, encoding="utf-8")

    def send(self, line):
        self.p.stdin.write(line + "\n")
        self.p.stdin.flush()
        result = self.p.stdout.readline().strip()
        if not result:
            raise RuntimeError("C++ simulator stopped")
        return result

    def close(self):
        self.p.stdin.close()
        self.p.wait(timeout=5)
        self.p.stdout.close()


def certificate(folder):
    openssl = shutil.which("openssl") or r"C:\Program Files\Git\usr\bin\openssl.exe"
    crt, key = folder / "test.pem", folder / "key.pem"
    subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
                    "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
                    "-keyout", "key.pem", "-out", "test.pem"], cwd=folder, check=True,
                   stderr=subprocess.PIPE)
    return str(crt), str(key)


def run(folder):
    db_path = folder / "simulation.sqlite3"
    credentials = seed(db_path)
    engine = connect(db_path)
    now = datetime.now(UTC)
    with Session(engine) as db:
        db.get(Settings, 1).stop_threshold_seconds = 3
        db.add(Shift(cell_id=1, standard_id=1, order_id=1, target=10,
                     starts_at=now-timedelta(minutes=2), ends_at=now+timedelta(minutes=10)))
        db.commit()
    engine.dispose()
    cert, key = certificate(folder)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"https://127.0.0.1:{sock.getsockname()[1]}"
        config = uvicorn.Config(create_app(db_path), log_level="error",
                                ssl_certfile=cert, ssl_keyfile=key)
        server = uvicorn.Server(config)
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        sim = Simulator()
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
                              verify=ssl.create_default_context(cafile=cert)) as client:
                scenario(client, credentials, sim)
        finally:
            sim.close()
            server.should_exit = True
            worker.join(8)
    with sqlite3.connect(db_path) as db:
        for table, count in (("passages", 2), ("stops", 1), ("decisions", 0)):
            sql = f"SELECT count(*) FROM {table}" + (" WHERE shift_id=2" if table != "decisions" else "")
            assert db.execute(sql).fetchone()[0] == count
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db.close()
    print("SQLite: 2 passages, 1 stop, 0 decisions; integrity_check=ok")


def scenario(client, credentials, sim, live=False, pause=print):
    headers = {"X-Device-Key": credentials["device"]}
    response = client.post("/device/heartbeat", headers=headers)
    response.raise_for_status()
    ctx = response.json()
    print("HTTPS heartbeat", response.status_code, "shift", ctx["shift_id"],
          "threshold", ctx["stop_threshold_seconds"])
    assert ctx["shift_id"] == 2
    sim.send("set device {device_id}".format(**ctx))
    sim.send("plan {shift_id} {start_ms} {end_ms} {stop_threshold_seconds}".format(**ctx))
    base = ctx["server_ms"] - (0 if live else 20000)
    # Virtual milliseconds. Transport paused while sensor samples keep arriving.
    for delta, beam, vibration, button in [
        (0,1,0,0), (10,0,0,0), (100,1,0,0), (130,1,0,0),
        (200,0,0,0), (230,0,0,0), (3130,0,0,0),
        (3500,0,1,1), (3540,0,1,1), (3600,0,0,0), (3640,0,0,0),
        (8100,1,0,0), (8130,1,0,0)]:
        assert sim.send(f"tick {base+delta} {beam} {vibration} {button}") == "ok"
    print("Offline:", sim.send("status"))
    assert sim.send('status') == 'passages=2 queued=3 lost=0'
    if live:
        assert ctx['stop_threshold_seconds'] == 3
        pause('Offline: inspect GET /passages?shift_id=2 before delivery')
        time.sleep(max(0, (base + 8200)/1000 - time.time()))
    for expected in ["/passages", "/stops", "/passages"]:
        original = sim.send("peek")
        route, raw = original.split(" ", 1)
        event = json.loads(raw)
        assert route == expected
        if route == "/stops":
            assert event["reason_id"] == 1 and event["vibration"] is True
            duration = datetime.fromisoformat(event["ends_at"]) - datetime.fromisoformat(event["starts_at"])
            assert duration.total_seconds() == 5
        for expected_status in (201, 200):
            assert sim.send("peek") == original
            r = client.post(route, json=event, headers=headers)
            assert r.status_code == expected_status, r.text
            saved = r.json()
            assert saved["event_id"] == event["event_id"] and saved["shift_id"] == 2
            print("HTTPS", route, r.status_code, "row", saved["id"], "event", saved["event_id"])
            if expected_status == 201:
                row = saved["id"]  # simulate a lost acknowledgement
            else:
                assert saved["id"] == row
                assert sim.send(f"ack {event['event_id']} 200") == "ok"
    print("Online:", sim.send("status"))
    assert sim.send("peek") == "empty"
    r = client.get("/shifts/2/metrics", auth=("planner", credentials["planner"]))
    metrics = r.json()
    assert metrics["actual"] == 2 and metrics["downtime_seconds"] == 0
    assert len(metrics["pending_ids"]) == 1
    print("HTTPS metrics", r.status_code, "actual=2 pending=1 confirmed_seconds=0")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp))
