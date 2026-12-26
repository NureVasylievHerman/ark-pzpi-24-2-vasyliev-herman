from datetime import UTC, datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator


class UtcTime(TypeDecorator):
    """SQLite stores UTC without an offset. Restore the offset on reads."""
    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Timezone required")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=UTC) if value is not None else None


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
    token_hash: Mapped[str | None] = mapped_column(unique=True)
    last_seen: Mapped[datetime | None] = mapped_column(UtcTime)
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


    standard: Mapped[Standard] = relationship(lazy="joined")

    @property
    def warning(self):
        if self.target * self.standard.seconds > (self.ends_at - self.starts_at).total_seconds():
            return "План перевищує нормативну потужність зміни"
        return None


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
        UniqueConstraint("device_id", "event_id"),
    )
    shift_id: Mapped[int] = mapped_column(ForeignKey("shifts.id"))
    starts_at: Mapped[datetime] = mapped_column(UtcTime)
    ends_at: Mapped[datetime] = mapped_column(UtcTime)
    reason_id: Mapped[int | None] = mapped_column(ForeignKey("reasons.id"))
    vibration: Mapped[bool]
    device_id: Mapped[int | None] = mapped_column(ForeignKey("devices.id"))
    event_id: Mapped[str | None]


class User(Record):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)


class Decision(Record):
    __tablename__ = "decisions"
    stop_id: Mapped[int] = mapped_column(ForeignKey("stops.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str]
    reason_id: Mapped[int | None] = mapped_column(ForeignKey("reasons.id"))
    decided_at: Mapped[datetime] = mapped_column(UtcTime)


class Settings(Record):
    __tablename__ = "settings"
    stop_threshold_seconds: Mapped[int]


class Audit(Record):
    __tablename__ = "audit"
    occurred_at: Mapped[datetime] = mapped_column(UtcTime)
    actor: Mapped[str]
    action: Mapped[str]
    status: Mapped[int]
    target_id: Mapped[int | None]
