import socket
import shutil
import threading
import time

import httpx
import pytest
import uvicorn

from app.main import create_app
from demo import seed


@pytest.fixture(scope="session")
def template(tmp_path_factory):
    path = tmp_path_factory.mktemp("seed") / "template.db"
    return path, seed(path)


@pytest.fixture
def credentials(template):
    return template[1]


@pytest.fixture
def database(tmp_path, template, monkeypatch):
    monkeypatch.delenv("CELL_LLM_URL", raising=False)
    return shutil.copyfile(template[0], tmp_path / "test.sqlite3")


@pytest.fixture
def api(database, credentials):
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
                client.auth = ("planner", credentials["planner"])
                client.headers["X-Device-Key"] = credentials["device"]
                yield client
        finally:
            server.should_exit = True
            worker.join(timeout=5)
            assert not worker.is_alive()
