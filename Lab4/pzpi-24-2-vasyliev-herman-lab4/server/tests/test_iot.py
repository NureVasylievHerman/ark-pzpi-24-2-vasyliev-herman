from datetime import datetime, UTC, timedelta
from sqlalchemy.orm import Session
from app.database import connect
from app.models import Shift


def test_shift_context(api, database):
    url = "/device/heartbeat"
    result = api.post(url).json()
    assert result["shift_id"] is None and result["device_id"] == 1
    now = datetime.now(UTC)
    with Session(connect(database)) as db:
        db.add(Shift(cell_id=1, standard_id=1, order_id=1, target=5,
                     starts_at=now-timedelta(minutes=1), ends_at=now+timedelta(minutes=1)))
        db.commit()
    ctx = api.post(url).json()
    assert ctx["start_ms"] <= ctx["server_ms"] < ctx["end_ms"]
    assert ctx["shift_id"] == 2 and ctx["stop_threshold_seconds"] == 180


def test_retry_stop(api):
    event = dict(shift_id=1, event_id="stop42", starts_at="2025-01-02T12:00:00Z",
                 ends_at="2025-01-02T12:30:00Z", vibration=True)
    first = api.post("/stops", json=event)
    again = api.post("/stops", json=event)
    assert first.status_code == 201 and again.status_code == 200
    assert first.json() == again.json()
    assert api.post("/stops", json=event | {"reason_id":1}).status_code == 409
    assert len(api.get("/stops").json()) == 2
