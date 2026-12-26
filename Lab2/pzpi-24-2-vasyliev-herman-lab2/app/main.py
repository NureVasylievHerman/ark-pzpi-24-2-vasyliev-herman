from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Body, Depends, FastAPI, Path, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import crud, models as m, schemas as s
from .database import DEFAULT_DB, connect, sessions

Id = Annotated[int, Path(gt=0, le=2**63 - 1, description="Ключ запису")]
ShiftFilter = Annotated[int | None, Query(gt=0, le=2**63 - 1, description="Ключ зміни")]
errors = {
    404: {"model": s.Error, "description": "Запис або пов’язаний об’єкт відсутній"},
    409: {"model": s.Error, "description": "Конфлікт даних або захищена історія"},
}
catalogs = [
    (m.Cell, s.Named, s.NamedOut, "Комірки", {"code": "C2", "name": "Комірка 2"}),
    (m.Order, s.Named, s.NamedOut, "Замовлення", {"code": "O2", "name": "Вал"}),
    (m.Reason, s.Named, s.NamedOut, "Причини", {"code": "R2", "name": "Налагодження"}),
    (m.Standard, s.StandardIn, s.StandardOut, "Нормативи", {"code": "T2", "seconds": 90}),
    (m.Device, s.DeviceIn, s.DeviceOut, "Пристрої", {"code": "D2", "cell_id": 1}),
    (m.Shift, s.ShiftIn, s.ShiftOut, "Зміни", {
        "cell_id": 1, "order_id": 1, "standard_id": 1, "target": 240,
        "starts_at": "2099-01-01T08:00:00Z", "ends_at": "2099-01-01T16:00:00Z"}),
]


def sample(value):
    return Body(openapi_examples={"demo": {"value": value}})


def resource(api, db_dep, model, output, label, schema=None, example=None):
    """One typed route set per resource. Events expose only read operations here."""
    path = "/" + model.__tablename__
    item = path + "/{key}"
    opts = {"tags": [label]}

    if schema:
        @api.get(path, response_model=list[output], summary="Список записів", **opts)
        def all_rows(db: Session = Depends(db_dep)):
            return db.scalars(select(model).order_by(model.id)).all()
    else:
        @api.get(path, response_model=list[output], summary="Журнал подій", **opts)
        def events(shift_id: ShiftFilter = None, db: Session = Depends(db_dep)):
            query = select(model).order_by(model.id)
            if shift_id is not None:
                query = query.where(model.shift_id == shift_id)
            return db.scalars(query).all()

    @api.get(item, response_model=output, responses={404: errors[404]},
             summary="Знайти запис за ключем", **opts)
    def read(key: Id, db: Session = Depends(db_dep)):
        return crud.get(db, model, key)

    if schema is None:
        return

    @api.post(path, response_model=output, status_code=201, responses=errors,
              summary="Створити запис", **opts)
    def create(data: schema = sample(example), db: Session = Depends(db_dep)):
        return crud.save(db, model, data)

    @api.put(item, response_model=output, responses=errors,
             summary="Замінити невикористаний запис або майбутній план", **opts)
    def replace(key: Id, data: schema = sample(example), db: Session = Depends(db_dep)):
        return crud.save(db, model, data, key)

    @api.delete(item, status_code=204, responses=errors,
                summary="Видалити невикористаний запис або майбутній план", **opts)
    def delete(key: Id, db: Session = Depends(db_dep)):
        crud.remove(db, model, key)


def create_app(path=DEFAULT_DB):
    engine = connect(path)
    session = sessions(engine)

    @asynccontextmanager
    async def lifespan(app):
        m.Base.metadata.create_all(engine)
        try:
            yield
        finally:
            engine.dispose()

    api = FastAPI(title="Облік операцій комірки", version="0.2.0", lifespan=lifespan,
                  description="Локальний API. Час ISO 8601 зі зміщенням. Приклади для demo.py.")

    @api.exception_handler(IntegrityError)
    async def conflict(request, exc):
        return JSONResponse(status_code=409, content={"detail": "Порушено обмеження БД"})

    for model, schema, output, label, example in catalogs:
        resource(api, session, model, output, label, schema, example)
    resource(api, session, m.Passage, s.PassageOut, "Проходи")
    resource(api, session, m.Stop, s.StopOut, "Зупинки")

    @api.post("/passages", status_code=201, response_model=s.PassageOut, tags=["Проходи"],
              responses={**errors, 200: {"model": s.PassageOut, "description": "Точний повтор"}},
              summary="Зареєструвати прохід за часом спостереження")
    def passage(response: Response, data: s.PassageIn = sample({
            "device_id": 1, "event_id": "p-03", "observed_at": "2025-01-02T09:00:00Z"}),
            db: Session = Depends(session)):
        row, created = crud.record_passage(db, data)
        if not created:
            response.status_code = 200
        return row

    @api.post("/stops", status_code=201, response_model=s.StopOut, tags=["Зупинки"],
              responses=errors, summary="Записати закритий інтервал без підтвердження причини")
    def stop(data: s.StopIn = sample({
            "shift_id": 1, "starts_at": "2025-01-02T11:00:00Z",
            "ends_at": "2025-01-02T11:05:00Z", "reason_id": 1, "vibration": False}),
            db: Session = Depends(session)):
        return crud.save(db, m.Stop, data)

    return api


app = create_app()

