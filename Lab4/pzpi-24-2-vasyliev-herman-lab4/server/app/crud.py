from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import models as m


def get(db: Session, model, key):
    if not 0 < key <= 2**63 - 1:
        raise HTTPException(422, "Ключ поза діапазоном")
    row = db.get(model, key)
    if row is None:
        raise HTTPException(404, f"{model.__tablename__}: запис {key} відсутній")
    return row


def begin_write(db):
    # Reserve the single SQLite writer before checking overlaps or duplicates.
    db.execute(text("BEGIN IMMEDIATE"))


def check_edit(db, row):
    if isinstance(row, m.Shift):
        if row.starts_at <= datetime.now(UTC):
            raise HTTPException(409, "Зміна вже почалася")
        return
    references = {
        m.Cell: [m.Shift.cell_id, m.Device.cell_id],
        m.Order: [m.Shift.order_id],
        m.Standard: [m.Shift.standard_id],
        m.Reason: [m.Stop.reason_id, m.Decision.reason_id],
        m.Device: [m.Passage.device_id, m.Stop.device_id],
    }
    for field in references[type(row)]:
        if db.scalar(select(field).where(field == row.id).limit(1)):
            raise HTTPException(409, "Запис уже використано")


def validate(db, model, data, key):
    if model is m.Device:
        get(db, m.Cell, data.cell_id)
    if model is m.Shift:
        for cls, fk in [(m.Cell, data.cell_id), (m.Order, data.order_id),
                        (m.Standard, data.standard_id)]:
            get(db, cls, fk)
        if data.starts_at <= datetime.now(UTC):
            raise HTTPException(409, "План має починатися в майбутньому")
        overlap = select(m.Shift.id).where(
            m.Shift.cell_id == data.cell_id, m.Shift.id != key,
            m.Shift.starts_at < data.ends_at, m.Shift.ends_at > data.starts_at,
        )
        if db.scalar(overlap):
            raise HTTPException(409, "Плани комірки перетинаються")
    if model is m.Stop:
        shift = get(db, m.Shift, data.shift_id)
        if data.reason_id is not None:
            get(db, m.Reason, data.reason_id)
        if not (shift.starts_at <= data.starts_at < data.ends_at <= shift.ends_at
                and data.ends_at <= datetime.now(UTC)):
            raise HTTPException(409, "Потрібен завершений інтервал у межах зміни")


def save(db, model, data, key=None, device=None):
    begin_write(db)
    if key is None:
        row = model()
    else:
        row = get(db, model, key)
        check_edit(db, row)
    if device:
        bind_device(db, device, get(db, m.Shift, data.shift_id).cell_id)
        row.device_id = device.id
        if data.event_id:
            previous = db.scalar(select(m.Stop).where(
                m.Stop.device_id == device.id, m.Stop.event_id == data.event_id))
            if previous:
                if any(getattr(previous, k) != v for k, v in data.model_dump().items()):
                    raise HTTPException(409, "Змінені дані повторної зупинки")
                db.commit()
                return previous, False
    validate(db, model, data, key)
    for field, value in data.model_dump().items():
        setattr(row, field, value)
    db.add(row)
    db.commit()
    db.refresh(row)
    return (row, True) if device else row


def remove(db, model, key):
    begin_write(db)
    row = get(db, model, key)
    check_edit(db, row)
    db.delete(row)
    db.commit()


def bind_device(db, device, cell_id):
    db.refresh(device)
    if device.cell_id != cell_id:
        raise HTTPException(403, "Інша комірка")
    device.last_seen = datetime.now(UTC)


def record_passage(db, data, device):
    begin_write(db)
    if device.id != data.device_id:
        raise HTTPException(403, "Інший пристрій")
    bind_device(db, device, device.cell_id)
    previous = db.scalar(select(m.Passage).where(
        m.Passage.device_id == device.id, m.Passage.event_id == data.event_id))
    if previous:
        if previous.observed_at != data.observed_at:
            raise HTTPException(409, "Інший час для наявної події")
        db.commit()
        return previous, False
    if data.observed_at > datetime.now(UTC):
        raise HTTPException(409, "Подія з майбутнього")
    shift_id = db.scalar(select(m.Shift.id).where(
        m.Shift.cell_id == device.cell_id,
        m.Shift.starts_at <= data.observed_at,
        data.observed_at < m.Shift.ends_at,
    ))
    row = m.Passage(**data.model_dump(), shift_id=shift_id)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row, True
