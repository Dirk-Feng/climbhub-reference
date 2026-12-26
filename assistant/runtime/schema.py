"""Trust boundaries. Durable state deliberately has no arbitrary message, token or fact field."""

import re
from datetime import date, datetime, time, timedelta
from typing import Annotated, Literal
from uuid import uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    StringConstraints,
    field_validator,
)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


Message = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Identifier = Annotated[int, Field(strict=True, gt=0)]
Facility = Literal[
    "停车场", "淋浴", "租鞋", "储物柜", "咖啡", "空调", "饮水机", "更衣室", "洗手间", "餐饮"
]
Sport = Literal["抱石", "难度"]
Interest = Literal["recent", "balance", "cheap", "near", "reviews", "offers", "calendar"]
Grade = Annotated[str, StringConstraints(pattern=r"^(V\d{1,2}|5\.\d{1,2}[A-D]?)$")]
City = Annotated[str, StringConstraints(min_length=2, max_length=12, pattern=r"^[一-鿿]+$")]
Origin = Literal["杭州中心"]
Money = Annotated[int, Field(ge=0, le=1000000)]
Distance = Annotated[float, Field(gt=0, le=5000)]


class Plan(Strict):
    city: City | None = None
    day: date | None = None
    start: int = Field(900, ge=0, lt=1440)
    minutes: int = Field(60, ge=1, le=1440)
    origin: Origin | None = None
    km: Distance | None = None
    facilities: list[Facility] = Field(default_factory=list, max_length=10)
    sport: Sport | None = None
    grade: Grade | None = None
    budget: Money | None = None
    prefer_budget: Money | None = None
    card: bool = False
    avoid_overhang: bool = False
    preferences: list[Interest] = Field(default_factory=list, max_length=8)
    prefer_facilities: list[Facility] = Field(default_factory=list, max_length=10)
    compare: bool = False
    alternatives: bool = False
    reference: Literal[1, 2] | None = None
    unsupported: bool = False

    def window(self):
        if not self.day:
            return {}
        start = datetime.combine(self.day, time.min) + timedelta(minutes=self.start)
        return {
            "at": start.isoformat(timespec="minutes"),
            "until": (start + timedelta(minutes=self.minutes)).isoformat(timespec="minutes"),
        }

    @property
    def hints(self):
        values = [self.city, self.sport, self.grade, *self.facilities]
        if self.day:
            values.append(f"{self.day} {self.window()['at'][-5:]}–{self.window()['until'][-5:]}")
        if self.budget is not None:
            values.append(f"单次票 ≤ {self.budget} 元")
        if self.prefer_budget is not None:
            values.append(f"偏好 · 单次票 {self.prefer_budget} 元以内")
        if self.km:
            values.append(f"{self.origin or '待确定起点'} {self.km:g} 公里内")
        if self.card:
            values.append("仅本人可用次卡")
        if self.avoid_overhang:
            values.append("避开大仰角")
        labels = {
            "balance": "静态平衡",
            "recent": "近期换线",
            "cheap": "低价优先",
            "near": "近距离",
            "reviews": "岩友反馈",
            "calendar": "营业排期",
            "offers": "在售票卡与活动",
        }
        values.extend(
            "偏好 · " + v for v in [*(labels[k] for k in self.preferences), *self.prefer_facilities]
        )
        return [s for s in values if s]


class Memory(Strict):
    plan: Plan = Field(default_factory=Plan)
    previous: list[Identifier] = Field(default_factory=list, max_length=3)
    selected: Identifier | None = None
    wall: Identifier | None = None
    turns: int = Field(0, ge=0)
    # UI preference only. Never an authorization credential.
    revoked: bool = False
    opted_in: bool = False
    pending_card: bool = False


class Turn(Strict):
    message: Message
    history: list[Message] = Field(default_factory=list, max_length=6)
    grant: SecretStr | None = None
    memory: Memory = Field(default_factory=Memory)
    strategy: Literal["dynamic", "full"] = "dynamic"
    traceId: Annotated[
        str,
        StringConstraints(pattern=r"^[a-f0-9]{8}-?[a-f0-9]{4}-?[a-f0-9]{4}-?[a-f0-9]{4}-?[a-f0-9]{12}$"),
    ] = Field(default_factory=lambda: uuid4().hex)

    @field_validator("grant")
    @classmethod
    def check_grant(cls, value):
        if value is not None:
            if not re.fullmatch("[a-zA-Z0-9_-]{32,128}", value.get_secret_value()):
                raise ValueError("invalid capability")
        return value


class Understanding(Strict):
    """A model can add constraints or request clarification. Confirmed constraints cannot disappear."""

    intent: Literal["search", "compare", "clarify", "refuse"]
    city: City | None
    day: date | None
    start: int | None
    minutes: int | None
    sport: Sport | None
    budget: Money | None
    km: Distance | None
    facilities: list[Facility]
    preferences: list[Interest]
    requires_card: bool
    avoid_overhang: bool
    missing: Literal["city", "time", "origin", "scope", "unknown"] | None


Fact = Literal[
    "venue",
    "time",
    "price",
    "access",
    "reset",
    "facilities",
    "feedback",
    "schedule",
    "market",
    "comparison",
    "limits",
]


class Proposal(Strict):
    """The live model may order evidence and write linked prose; no free-form factual claims."""

    decision: Literal["recommend", "clarify", "none"]
    shopId: int | None
    wording: str
    priority: list[Fact]
    missing: Literal["city", "time", "origin", "scope", "unknown"] | None


class NoArgs(Strict):
    pass


class Candidate(Strict):
    id: Identifier


class Fault(Exception):
    """Only immutable, internal error codes; never provider or upstream exception strings."""
