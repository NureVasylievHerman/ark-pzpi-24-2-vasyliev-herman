import socket
import sqlite3
import threading
import time

import httpx
import pytest
import uvicorn

from app.main import catalogs, create_app
from demo import seed


@pytest.fixture
def database(tmp_path):
    path = tmp_path / "test.sqlite3"
    assert seed(path)
    return path


@pytest.fixture
def api(database):
    """Use a real loopback socket and an isolated SQLite file per test."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(
            create_app(database), log_level="error", timeout_graceful_shutdown=2))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            for _ in range(500):
                if server.started:
                    break
                time.sleep(0.01)
            assert server.started
            with httpx.Client(base_url=url, trust_env=False) as client:
                yield client
        finally:
            server.should_exit = True
            worker.join(timeout=5)
            assert not worker.is_alive()


@pytest.mark.parametrize("model,example", [(row[0], row[-1]) for row in catalogs])
def test_crud(api, model, example):
    path = "/" + model.__tablename__
    created = api.post(path, json=example)
    assert created.status_code == 201
    item = path + "/" + str(created.json()["id"])
    assert created.json() in api.get(path).json()
    assert api.get(item).json() == created.json()
    assert api.post(path, json=example).status_code == 409
    changes = {"target": 200} if path == "/shifts" else {"code": "changed"}
    updated = api.put(item, json=example | changes)
    assert updated.status_code == 200
    assert updated.json() == created.json() | changes
    assert api.delete(item).status_code == 204
    assert api.get(item).status_code == 404


@pytest.mark.parametrize("model,example", [(row[0], row[-1]) for row in catalogs])
def test_history(api, model, example):
    item = f"/{model.__tablename__}/1"
    before = api.get(item).json()
    assert api.put(item, json=example).status_code == 409
    assert api.delete(item).status_code == 409
    assert api.get(item).json() == before


def test_shift_rules(api):
    plan = catalogs[-1][-1]
    assert api.post("/shifts", json=plan | {"order_id": 88}).status_code == 404
    assert api.post("/shifts", json=plan | {"target": 0}).status_code == 422
    assert api.post("/shifts", json=plan | {"target": True}).status_code == 422
    assert api.post("/shifts", json=plan | {"ends_at": plan["starts_at"]}).status_code == 422
    assert api.post("/shifts", json=plan | {"starts_at": "2099-01-01T08:00"}).status_code == 422
    assert api.post("/shifts", json=plan).status_code == 201
    second = plan | {"starts_at": plan["ends_at"], "ends_at": "2099-01-01T19:00:00Z"}
    assert api.post("/shifts", json=second).status_code == 201
    overlap = second | {"starts_at": "2099-01-01T15:59:59Z"}
    assert api.put("/shifts/3", json=overlap).status_code == 409
    assert api.get("/shifts/3").json()["starts_at"] == plan["ends_at"]


def test_passages(api, database):
    event = {"device_id": 1, "event_id": "start", "observed_at": "2025-01-02T10:00:00+02:00"}
    first = api.post("/passages", json=event)
    assert first.status_code == 201 and first.json()["shift_id"] == 1
    assert first.json()["observed_at"] == "2025-01-02T08:00:00Z"
    assert api.get("/passages/3").json() == first.json()
    repeat = api.post("/passages", json=event)
    assert repeat.status_code == 200 and repeat.json() == first.json()
    end = event | {"observed_at": "2025-01-02T16:00:00Z"}
    assert api.post("/passages", json=end).status_code == 409
    assert api.post("/passages", json=end | {"event_id": "end"}).json()["shift_id"] is None
    assert api.post("/passages", json=event | {"device_id": 77}).status_code == 404
    assert len(api.get("/passages?shift_id=1").json()) == 3
    assert api.delete("/passages/1").status_code == 405
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT COUNT(*) FROM passages").fetchone() == (4,)
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []


def test_stops(api):
    data = {"shift_id": 1, "starts_at": "2025-01-02T12:00:00Z",
            "ends_at": "2025-01-02T12:05:00Z", "vibration": False}
    assert api.post("/stops", json=data | {"reason_id": 99}).status_code == 404
    outside = data | {"ends_at": "2025-01-02T16:05:00Z"}
    assert api.post("/stops", json=outside).status_code == 409
    result = api.post("/stops", json=data)
    assert result.status_code == 201 and result.json()["reason_id"] is None
    assert api.post("/stops", json=data).status_code == 409
    assert api.get("/stops/2").json() == result.json()
    assert len(api.get("/stops?shift_id=1").json()) == 2
    assert api.put("/stops/2", json=data).status_code == 405


def test_validation(api):
    assert api.post("/cells", json={"code": " ", "name": "A"}).status_code == 422
    assert api.post("/standards", json={"code": "T", "seconds": -1}).status_code == 422
    assert api.post("/devices", json={"code": "D", "cell_id": 7}).status_code == 404
    assert api.get("/cells/0").status_code == 422


def test_contract(api, database):
    assert not seed(database)
    assert "Swagger UI" in api.get("/docs").text
    paths = api.get("/openapi.json").json()["paths"]
    assert len(paths) == 16 and sum(map(len, paths.values())) == 36
    for url, methods in paths.items():
        for method in {"post", "put"} & methods.keys():
            body = methods[method]["requestBody"]["content"]["application/json"]
            assert body["examples"]["demo"]["value"]
    assert len(api.get("/passages").json()) == 2

def test_sqlite_constraints(database):
    from sqlalchemy.exc import IntegrityError
    from app.database import connect

    engine = connect(database)
    with engine.connect() as conn:
        assert conn.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        for sql in [
            "DELETE FROM orders WHERE id = 1",
            "UPDATE shifts SET target = 0",
            "INSERT INTO devices(code, cell_id) VALUES ('unknown', 777)",
            "UPDATE stops SET ends_at = starts_at",
        ]:
            with pytest.raises(IntegrityError):
                conn.exec_driver_sql(sql)
            conn.rollback()
        assert conn.exec_driver_sql("PRAGMA integrity_check").scalar() == "ok"
    engine.dispose()


def test_reopen_file(api, database):
    from app.database import connect
    from app.models import Order
    from sqlalchemy.orm import Session

    created = api.post("/orders", json={"code": "new", "name": "Вал"})
    assert created.status_code == 201
    engine = connect(database)
    with Session(engine) as db:
        assert db.get(Order, created.json()["id"]).name == "Вал"
    engine.dispose()
