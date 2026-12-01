from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, field_validator


class RoutingDecision(BaseModel):
    agent:       Literal["email", "research", "calendar", "travel"]
    reason:      str
    collaborate: bool = False
    next_agent:  Literal["email", "research", "calendar", "travel"] | None = None


class EmailSendAction(BaseModel):
    action:  Literal["send"]
    to:      EmailStr
    subject: str
    body:    str

    @field_validator("subject")
    @classmethod
    def subject_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Email subject cannot be empty")
        return v.strip()

    @field_validator("body")
    @classmethod
    def body_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Email body cannot be empty")
        return v.strip()


class EmailReadAction(BaseModel):
    action: Literal["read"]


class CalendarCreateAction(BaseModel):
    action:         Literal["create"]
    title:          str
    date:           str
    time:           str
    duration_hours: int = 1
    description:    str = ""

    @field_validator("date")
    @classmethod
    def validate_date(cls, v):
        try:
            datetime.strptime(v, "%Y-%m-%d")
        except ValueError:
            raise ValueError(f"Date must be YYYY-MM-DD, got: {v}")
        return v

    @field_validator("time")
    @classmethod
    def validate_time(cls, v):
        try:
            datetime.strptime(v, "%H:%M")
        except ValueError:
            raise ValueError(f"Time must be HH:MM (24h), got: {v}")
        return v

    @field_validator("duration_hours")
    @classmethod
    def validate_duration(cls, v):
        if v < 1 or v > 24:
            raise ValueError(f"Duration must be 1-24 hours, got: {v}")
        return v


class CalendarListAction(BaseModel):
    action:     Literal["list"]
    days_ahead: int = 7

    @field_validator("days_ahead")
    @classmethod
    def validate_days(cls, v):
        if v < 1 or v > 90:
            raise ValueError(f"days_ahead must be 1-90, got: {v}")
        return v


class TravelSearchPlace(BaseModel):
    action: Literal["search_place"]
    query:  str

    @field_validator("query")
    @classmethod
    def query_not_empty(cls, v):
        if not v.strip():
            raise ValueError("Search query cannot be empty")
        return v.strip()


class TravelNearby(BaseModel):
    action:   Literal["nearby"]
    lat:      str
    lon:      str
    category: str = "tourism"


class ChatRequest(BaseModel):
    message:    str
    agent_mode: Literal["auto","collaborate","email","research","calendar","travel"] = "auto"
    session_id: str = "default"

    @field_validator("message")
    @classmethod
    def message_valid(cls, v):
        s = v.strip()
        if not s:
            raise ValueError("Message cannot be empty")
        if len(s) > 4000:
            raise ValueError("Message too long (max 4000 chars)")
        return s


class ChatResponse(BaseModel):
    reply:        str
    agent_name:   str
    provider:     str
    latency_ms:   int
    collaborated: bool = False
    step1_agent:  str | None = None
    step1_reply:  str | None = None
    step2_agent:  str | None = None
    step2_reply:  str | None = None


class HealthResponse(BaseModel):
    status:   str
    env:      str
    services: dict
