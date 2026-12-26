from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


class UtcTime(TypeDecorator):
    """SQLite stores UTC without an offset. Restore the offset on reads."""
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value.tzinfo is None:
            raise ValueError("Timezone required")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class Record(Base):
    __abstract__ = True
    id: Mapped[int] = mapped_column(primary_key=True)


class Catalog(Record):
    __abstract__ = True
    code: Mapped[str] = mapped_column(unique=True)
    name: Mapped[str]


class Cell(Catalog):
    __tablename__ = "cells"


class Order(Catalog):
    __tablename__ = "orders"


class Reason(Catalog):
    __tablename__ = "reasons"


class Standard(Record):
    __tablename__ = "standards"
    __table_args__ = (CheckConstraint("seconds > 0"),)
    code: Mapped[str] = mapped_column(unique=True)
    seconds: Mapped[int]


class Device(Record):
    __tablename__ = "devices"
    code: Mapped[str] = mapped_column(unique=True)
    cell_id: Mapped[int] = mapped_column(ForeignKey("cells.id"))


class Shift(Record):
    __tablename__ = "shifts"
    __table_args__ = (
        CheckConstraint("target > 0"),
        CheckConstraint("starts_at < ends_at"),
        UniqueConstraint("cell_id", "starts_at"),
    )
    cell_id: Mapped[int] = mapped_column(ForeignKey("cells.id"))
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"))
    standard_id: Mapped[int] = mapped_column(ForeignKey("standards.id"))
    starts_at: Mapped[datetime] = mapped_column(UtcTime)
    ends_at: Mapped[datetime] = mapped_column(UtcTime)
    target: Mapped[int]


class Passage(Record):
    __tablename__ = "passages"
    __table_args__ = (UniqueConstraint("device_id", "event_id"),)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    event_id: Mapped[str]
    observed_at: Mapped[datetime] = mapped_column(UtcTime)
    shift_id: Mapped[int | None] = mapped_column(ForeignKey("shifts.id"), index=True)


class Stop(Record):
    __tablename__ = "stops"
    __table_args__ = (
        CheckConstraint("starts_at < ends_at"),
        UniqueConstraint("shift_id", "starts_at"),
    )
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.id"))
    starts_at: Mapped[datetime] = mapped_column(UtcTime)
    ends_at: Mapped[datetime] = mapped_column(UtcTime)
    reason_id: Mapped[int | None] = mapped_column(ForeignKey("reasons.id"))
    vibration: Mapped[bool]
