"""Operating policy and the display order shared by the web and Excel."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from ..store import decode

Mode = Literal["block", "warn", "off"]
Channel = Literal["official", "proposed"]


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    staffing: Mode = "block"
    leader: Mode = "block"
    overlap: Mode = "block"
    leaders: StrictInt | None = Field(default=None, ge=0, le=100)
    partners: StrictInt = Field(default=1, ge=1, le=100)
    headcount: StrictInt | None = Field(default=None, ge=1, le=100)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    official: RuleSet = Field(default_factory=RuleSet)
    proposed: RuleSet = Field(default_factory=RuleSet)
    confirm_swaps: bool = False
    revision: int = 0


def policy(conn):
    result = conn.execute(
        "SELECT value FROM web_meta WHERE key='operating_policy'"
    ).fetchone()
    return Policy.model_validate(decode(result[0])) if result else Policy()


# Key, settings label, web label, Excel label (0 = daily status).
CHECK_RULES = {
    "leader": ("Điều độ viên phụ trách", "Phụ trách", "Check_ĐĐVPT"),
    "overlap": ("Gối ca", "Gối ca", "Check_gối ca (rule 2)"),
    "staffing": ("Đủ người mỗi ca", "Tổng ca", "Tổng số ca"),
}
CHECK_ROWS = [
    {"rule": key, "label": web + suffix, "excel": excel + suffix, "shift": shift}
    for key, (_, web, excel) in CHECK_RULES.items()
    for shift in ((1, 2, 3) if key == "staffing" else (0,))
    for suffix in [f" {shift}" if shift else ""]
]
