"""Create a small historical fixture only in a completely empty database."""
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import models as m
from app.crud import begin_write
from app.database import DEFAULT_DB, connect


from secrets import token_urlsafe
from app.security import hash_password, rotate_key


def seed(path=DEFAULT_DB, extended=False):
    engine = connect(path)
    m.Base.metadata.create_all(engine)

    def at(hour, minute=0):
        return datetime(2025, 1, 2, hour, minute, tzinfo=UTC)

    with Session(engine) as db:
        begin_write(db)
        if any(db.scalar(select(table.c.id).limit(1)) for table in m.Base.metadata.sorted_tables):
            return False
        db.add_all([m.Cell(id=1, code="C1", name="Комірка 1"),
                    m.Order(id=1, code="O1", name="Втулка"),
                    m.Reason(id=1, code="R1", name="Очікування матеріалу"),
                    m.Standard(id=1, code="T1", seconds=120)])
        db.flush()
        db.add_all([m.Device(id=1, code="D1", cell_id=1),
                    m.Shift(id=1, cell_id=1, order_id=1, standard_id=1,
                            starts_at=at(8), ends_at=at(16), target=240)])
        db.flush()
        db.add_all([m.Passage(device_id=1, event_id="p-01", observed_at=at(10), shift_id=1),
                    m.Passage(device_id=1, event_id="p-02", observed_at=at(10, 15), shift_id=1),
                    m.Stop(shift_id=1, starts_at=at(10, 3), ends_at=at(10, 15),
                           reason_id=1, vibration=False)])
        secrets = {}
        for role in ["Administrator", "Planner", "Operator"]:
            login = role.lower()
            secrets[login] = token_urlsafe(15)
            db.add(m.User(username=login, role=role,
                          password_hash=hash_password(secrets[login])))
        db.add(m.Settings(id=1, stop_threshold_seconds=180))
        secrets["device"] = rotate_key(db.get(m.Device, 1))
        if extended:
            db.add(m.Reason(id=2, code="R2", name="Налагодження"))
            db.flush()
            db.add_all([
                m.Stop(shift_id=1, starts_at=at(10, 10), ends_at=at(10, 14),
                       reason_id=None, vibration=True),
                m.Stop(shift_id=1, starts_at=at(12), ends_at=at(12, 5),
                       reason_id=2, vibration=False),
                m.Shift(id=2, cell_id=1, order_id=1, standard_id=1,
                        starts_at=at(16), ends_at=at(17), target=1)])
            db.flush()
            db.add(m.Passage(device_id=1, event_id="later", observed_at=at(16, 5), shift_id=2))
        db.commit()
    engine.dispose()
    return secrets


if __name__ == "__main__":
    credentials = seed(extended=True)
    if credentials:
        print("Нові локальні облікові дані. Збережіть їх у менеджері паролів.")
        for login, value in credentials.items():
            print(login, value)
    else:
        print("База не порожня. Дані й ключі не змінено.")
