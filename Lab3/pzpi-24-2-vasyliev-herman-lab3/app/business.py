from datetime import UTC, date, datetime

from fastapi import Body, Depends, HTTPException, Query
from sqlalchemy import func, select

from . import crud, models as m, schemas as s
from .summary import summarize


def current(db, shift_id):
    """For each stop, project only the latest decision in insertion order."""
    stops = db.scalars(select(m.Stop).where(
        m.Stop.shift_id == shift_id).order_by(m.Stop.id)).all()
    history = db.scalars(select(m.Decision).join(m.Stop).where(
        m.Stop.shift_id == shift_id).order_by(m.Decision.id))
    latest = {item.stop_id: item for item in history}
    return [(stop, latest.get(stop.id)) for stop in stops]


def decide(db, key, data, user):
    crud.begin_write(db)
    stop = crud.get(db, m.Stop, key)
    if data.action == "confirm":
        crud.get(db, m.Reason, data.reason_id)
        for other, decision in current(db, stop.shift_id):
            if other.id == key or not decision or decision.action != "confirm":
                continue
            if other.starts_at < stop.ends_at and stop.starts_at < other.ends_at:
                raise HTTPException(409, "Перетин підтверджених простоїв")
    entry = m.Decision(stop_id=key, user_id=user.id, decided_at=datetime.now(UTC),
                       **data.model_dump())
    db.add(entry)
    db.commit()
    return entry


def calculate(db, key):
    plan = crud.get(db, m.Shift, key)
    actual = db.scalar(select(func.count(m.Passage.id)).where(m.Passage.shift_id == key))
    pending, dismissed, evidence = [], [], []
    groups = {}
    for stop, decision in current(db, key):
        if not decision:
            pending.append(stop.id)
        elif decision.action == "dismiss":
            dismissed.append(stop.id)
        else:
            reason = db.get(m.Reason, decision.reason_id)
            seconds = (stop.ends_at - stop.starts_at).total_seconds()
            evidence.append({"id": stop.id, "code": reason.code, "seconds": seconds})
            group = groups.setdefault(reason.id, s.ReasonTotal(
                code=reason.code, name=reason.name, seconds=0, stop_ids=[]))
            group.seconds = round(group.seconds + seconds, 6)
            group.stop_ids.append(stop.id)
    ordered = sorted(groups.values(), key=lambda g: (-g.seconds, g.code))
    result = s.Totals(
        shift_id=key, target=plan.target, actual=actual,
        percent=round(100 * actual / plan.target, 2),
        remaining=max(plan.target - actual, 0), pending_ids=pending,
        dismissed_ids=dismissed, by_reason=ordered,
        downtime_seconds=round(sum(g.seconds for g in ordered), 6))
    return result, evidence


def attach(api, session, access):
    read = {"tags": ["Облік"], "dependencies": [Depends(access.user)]}

    @api.post("/stops/{key}/decisions", response_model=s.DecisionOut,
              tags=["Облік"], status_code=201)
    def classify(key: int, data: s.DecisionIn = Body(openapi_examples={
            "confirm": {"value": {"action": "confirm", "reason_id": 1}},
            "dismiss": {"value": {"action": "dismiss"}}}),
            user=Depends(access.allow("Operator")), db=Depends(session)):
        return decide(db, key, data, user)

    @api.get("/stops/{key}/decisions", response_model=list[s.DecisionOut], **read)
    def history(key: int, db=Depends(session)):
        crud.get(db, m.Stop, key)
        return db.scalars(select(m.Decision).where(
            m.Decision.stop_id == key).order_by(m.Decision.id)).all()

    @api.get("/shifts/{key}/metrics", response_model=s.Totals, **read)
    def metrics(key: int, db=Depends(session)):
        return calculate(db, key)[0]

    @api.get("/archive", response_model=list[s.ShiftOut], **read)
    def archive(cell_id: int | None = Query(None, gt=0, le=2**63-1),
                day: date | None = None, db=Depends(session)):
        query = select(m.Shift).where(m.Shift.ends_at <= datetime.now(UTC))
        if cell_id:
            query = query.where(m.Shift.cell_id == cell_id)
        if day:
            query = query.where(m.Shift.starts_at >= datetime.combine(day, datetime.min.time(), UTC),
                                m.Shift.starts_at <= datetime.combine(day, datetime.max.time(), UTC))
        return db.scalars(query.order_by(m.Shift.starts_at.desc())).all()

    @api.get("/shifts/{key}/summary", response_model=s.Summary, tags=["Облік"],
             dependencies=[Depends(access.allow("Planner"))])
    def summary(key: int, db=Depends(session)):
        if crud.get(db, m.Shift, key).ends_at > datetime.now(UTC):
            raise HTTPException(409, "Зміна ще не завершилася")
        return summarize(*calculate(db, key))
