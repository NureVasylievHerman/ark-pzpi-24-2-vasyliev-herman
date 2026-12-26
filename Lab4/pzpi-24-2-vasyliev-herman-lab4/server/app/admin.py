from datetime import UTC, date, datetime

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import crud, models as m, schemas as s
from .security import hash_password, rotate_key


def attach(api, session, access):
    admin = access.allow("Administrator")
    only = {"tags": ["Адміністрування"], "dependencies": [Depends(admin)]}

    @api.middleware("http")
    async def audit(request: Request, call_next):
        response = await call_next(request)
        route = request.scope.get("route")
        if route and (request.method != "GET" or response.status_code >= 400):
            # A separate transaction keeps failed submissions after rollback.
            with Session(api.state.engine) as db:
                key = request.path_params.get("key", "")
                db.add(m.Audit(
                    actor=getattr(request.state, "actor", "anonymous"),
                    action=f"{request.method} {route.path}",
                    target_id=int(key) if key.isascii() and key.isdigit() and len(key) < 19 else None,
                    occurred_at=datetime.now(UTC), status=response.status_code))
                db.commit()
        return response

    @api.get("/me", response_model=s.UserOut, tags=["Доступ"])
    def me(user=Depends(access.user)):
        return user

    @api.get("/users", response_model=list[s.UserOut], **only)
    def users(db=Depends(session)):
        return db.scalars(select(m.User).order_by(m.User.id)).all()

    @api.post("/users", status_code=201, response_model=s.UserOut, **only)
    def add_user(data: s.UserIn, db=Depends(session)):
        row = m.User(username=data.username, role=data.role,
                     password_hash=hash_password(data.password.get_secret_value()))
        db.add(row)
        db.commit()
        return row

    @api.patch("/users/{key}", response_model=s.UserOut, tags=["Адміністрування"])
    def change_user(key: int, data: s.UserChange, actor=Depends(admin), db=Depends(session)):
        crud.begin_write(db)
        row = crud.get(db, m.User, key)
        if row.id == actor.id and (data.active is False or data.role not in (None, actor.role)):
            raise HTTPException(409, "Не можна вимкнути себе або змінити власну роль")
        if data.password:
            row.password_hash = hash_password(data.password.get_secret_value())
        if data.active is not None:
            row.active = data.active
        if data.role:
            row.role = data.role
        db.commit()
        return row

    @api.get("/settings", response_model=s.Threshold, **only)
    def settings(db=Depends(session)):
        return crud.get(db, m.Settings, 1)

    @api.put("/settings", response_model=s.Threshold, **only)
    def update_settings(data: s.Threshold, db=Depends(session)):
        row = crud.get(db, m.Settings, 1)
        row.stop_threshold_seconds = data.stop_threshold_seconds
        db.commit()
        return row

    @api.get("/activity", response_model=list[s.Activity], **only)
    def activity(db=Depends(session)):
        return db.scalars(select(m.Device).order_by(m.Device.id)).all()

    @api.post("/devices/{key}/rotate-key", **only)
    def rotate(key: int, db=Depends(session)) -> dict[str, str]:
        row = crud.get(db, m.Device, key)
        token = rotate_key(row)
        db.commit()
        return {"device_key": token}

    @api.post("/device/heartbeat", response_model=s.Heartbeat, tags=["Пристрій"])
    def heartbeat(device=Depends(access.device), db=Depends(session)):
        now = datetime.now(UTC)
        device.last_seen = now
        shift = db.scalar(select(m.Shift).where(
            m.Shift.cell_id == device.cell_id,
            m.Shift.starts_at <= now, now < m.Shift.ends_at))
        threshold = crud.get(db, m.Settings, 1).stop_threshold_seconds
        db.commit()
        return s.Heartbeat(
            stop_threshold_seconds=threshold, server_ms=int(now.timestamp() * 1000),
            device_id=device.id, cell_id=device.cell_id,
            shift_id=shift.id if shift else None,
            start_ms=int(shift.starts_at.timestamp() * 1000) if shift else None,
            end_ms=int(shift.ends_at.timestamp() * 1000) if shift else None)

    @api.get("/audit", response_model=list[s.AuditOut], **only)
    def log(day: date | None = None, actor: str | None = None,
            action: str | None = None, status: int | None = None, db=Depends(session)):
        q = select(m.Audit).order_by(m.Audit.id.desc())
        if day:
            q = q.where(m.Audit.occurred_at >= datetime.combine(day, datetime.min.time(), UTC),
                        m.Audit.occurred_at <= datetime.combine(day, datetime.max.time(), UTC))
        if actor:
            q = q.where(m.Audit.actor == actor)
        if action:
            q = q.where(m.Audit.action == action)
        if status:
            q = q.where(m.Audit.status == status)
        return db.scalars(q).all()
