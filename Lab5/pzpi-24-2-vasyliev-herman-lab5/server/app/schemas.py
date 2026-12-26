from typing import Annotated, Literal
from pydantic import SecretStr, AfterValidator

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Key = Annotated[int, Field(gt=0, le=2**63 - 1, strict=True)]
Code = Annotated[str, Field(min_length=1, max_length=64, examples=["C-01"])]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True,
                              from_attributes=True)


class Named(Input):
    code: Code
    name: str = Field(min_length=1, max_length=120, examples=["Лінія 1"])


class StandardIn(Input):
    code: Code
    seconds: Key = Field(examples=[120])


class DeviceIn(Input):
    code: Code
    cell_id: Key = Field(examples=[1])


class Interval(Input):
    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def ordered(self):
        if self.starts_at >= self.ends_at:
            raise ValueError("Кінець має бути пізніше за початок")
        return self


class ShiftIn(Interval):
    cell_id: Key
    order_id: Key
    standard_id: Key
    target: Key


class PassageIn(Input):
    device_id: Key
    event_id: Code
    observed_at: AwareDatetime


class StopIn(Interval):
    event_id: Code | None = None
    shift_id: Key
    reason_id: Key | None = Field(None, description="Запропонована причина")
    vibration: bool = Field(strict=True)


class Identified(Input):
    id: int


class NamedOut(Named, Identified):
    pass


class StandardOut(StandardIn, Identified):
    pass


class DeviceOut(DeviceIn, Identified):
    pass


class ShiftOut(ShiftIn, Identified):
    warning: str | None


class PassageOut(PassageIn, Identified):
    shift_id: int | None


class StopOut(StopIn, Identified):
    pass


class Error(BaseModel):
    detail: str


Role = Literal["Administrator", "Planner", "Operator"]
def basic_password(secret):
    value = secret.get_secret_value()
    if not value.isascii() or not value.isprintable() or not value.strip():
        raise ValueError("Потрібні друковані символи ASCII")
    return secret


Password = Annotated[SecretStr, Field(min_length=12, max_length=128), AfterValidator(basic_password)]


class UserIn(Input):
    username: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,48}$")
    password: Password
    role: Role


class UserChange(Input):
    active: bool | None = Field(None, strict=True)
    role: Role | None = None
    password: Password | None = None


class UserOut(Identified):
    username: str
    role: Role
    active: bool


class Threshold(Input):
    stop_threshold_seconds: int = Field(strict=True, ge=1, le=86400, examples=[180])


class DecisionIn(Input):
    action: Literal["confirm", "dismiss"]
    reason_id: Key | None = None

    @model_validator(mode="after")
    def check_reason(self):
        if (self.action == "confirm") != (self.reason_id is not None):
            raise ValueError("Причина потрібна лише для підтвердження")
        return self


class DecisionOut(DecisionIn, Identified):
    stop_id: int
    user_id: int
    decided_at: AwareDatetime


class Activity(Identified):
    code: str
    cell_id: int
    last_seen: AwareDatetime | None


class AuditOut(Identified):
    occurred_at: AwareDatetime
    actor: str
    action: str
    status: int
    target_id: int | None


class ReasonTotal(Input):
    code: str
    name: str
    seconds: float
    stop_ids: list[int]


class Totals(Input):
    shift_id: int
    target: int
    actual: int
    percent: float
    remaining: int
    pending_ids: list[int]
    dismissed_ids: list[int]
    downtime_seconds: float
    by_reason: list[ReasonTotal]


class Summary(Input):
    source: Literal["local", "llm", "none"]
    text: str
    groups: list[ReasonTotal]


class Heartbeat(Threshold):
    server_ms: int
    device_id: int
    cell_id: int
    shift_id: int | None
    start_ms: int | None
    end_ms: int | None
