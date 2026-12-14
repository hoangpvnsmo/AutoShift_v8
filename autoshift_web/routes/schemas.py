from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Credentials(Input):
    username: str = Field(min_length=1, max_length=60, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=1, max_length=256)


class Setup(Credentials):
    name: str = Field(min_length=1, max_length=120)


class Account(Setup):
    role: str
    employee_id: StrictInt | None = None


class Clear(Input):
    confirmation: str


class NewYear(Input):
    year: StrictInt


class Personnel(Input):
    job_title: str | None = Field(default=None, max_length=120)
    notify_all_swaps: StrictBool | None = None
    email: str | None = Field(default=None, max_length=254)
    effective_from: str
    employee_id: StrictInt = Field(ge=1)
    name: str = Field(min_length=1, max_length=120)
    role: str
    leader: StrictBool
    can_night: StrictBool
    can_morning: StrictBool
    can_afternoon: StrictBool
    admin_support: StrictBool
    admin_holiday_support: StrictBool


class Holiday(Input):
    day: str
    name: str = Field(min_length=1, max_length=120)


class Calendar(Input):
    holidays: list[Holiday] = Field(max_length=366)
    core_days: list[str] = Field(max_length=366)
    rules: dict


class Task(Input):
    employee_id: StrictInt
    day: str
    minutes: StrictInt = Field(ge=1, le=100000)
    description: str = Field(min_length=1, max_length=1000)


class Action(Input):
    action: str
