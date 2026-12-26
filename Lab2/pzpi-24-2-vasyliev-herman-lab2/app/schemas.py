from typing import Annotated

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
    pass


class PassageOut(PassageIn, Identified):
    shift_id: int | None


class StopOut(StopIn, Identified):
    pass


class Error(BaseModel):
    detail: str
