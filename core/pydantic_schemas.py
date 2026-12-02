import math
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

ALLOWED_OVERPASS_CATEGORIES = ("tourism", "amenity", "leisure", "shop", "historic", "natural")
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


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
    action:      Literal["read"]
    max_results: int = Field(default=5, ge=1, le=20)
    query:       str = ""


class EmailDetailAction(BaseModel):
    action:     Literal["get_email"]
    message_id: str

    @field_validator("message_id")
    @classmethod
    def message_id_not_empty(cls, v):
        if not v.strip():
            raise ValueError("message_id cannot be empty")
        return v.strip()


class CalendarCreateAction(BaseModel):
    action:         Literal["create"]
    title:          str
    date:           str
    time:           str
    duration_hours: int = 1
    description:    str = ""
    timezone:       str | None = None

    @field_validator("title")
    @classmethod
    def validate_title(cls, v):
        if not v.strip():
            raise ValueError("Event title cannot be empty")
        return v.strip()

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

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, v):
        if v is None or not v.strip():
            return None
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(v.strip())
        except ZoneInfoNotFoundError:
            raise ValueError(f"Invalid IANA timezone: {v}")
        return v.strip()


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
    lat:      float | str
    lon:      float | str
    category: Literal["tourism", "amenity", "leisure", "shop", "historic", "natural"] = "tourism"

    @field_validator("lat")
    @classmethod
    def validate_lat(cls, v):
        try:
            val = float(v)
        except (ValueError, TypeError):
            raise ValueError(f"Invalid latitude: {v}")
        if not math.isfinite(val) or val < -90.0 or val > 90.0:
            raise ValueError(f"Latitude must be between -90 and 90, got: {val}")
        return val

    @field_validator("lon")
    @classmethod
    def validate_lon(cls, v):
        try:
            val = float(v)
        except (ValueError, TypeError):
            raise ValueError(f"Invalid longitude: {v}")
        if not math.isfinite(val) or val < -180.0 or val > 180.0:
            raise ValueError(f"Longitude must be between -180 and 180, got: {val}")
        return val


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message:    str
    agent_mode: Literal["auto", "collaborate", "email", "research", "calendar", "travel"] = "auto"
    session_id: str = Field(default="default", pattern=SESSION_ID_PATTERN)
    timezone:   str | None = None

    @field_validator("message")
    @classmethod
    def message_valid(cls, v):
        s = v.strip()
        if not s:
            raise ValueError("Message cannot be empty")
        if len(s) > 4000:
            raise ValueError("Message too long (max 4000 chars)")
        return s

    @field_validator("timezone")
    @classmethod
    def timezone_valid(cls, v):
        if v is None or not v.strip():
            return None
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
        try:
            ZoneInfo(v.strip())
        except ZoneInfoNotFoundError:
            raise ValueError(f"Invalid IANA timezone: {v}")
        return v.strip()


class PendingActionOut(BaseModel):
    id:          str
    session_id:  str
    agent:       str
    action_type: str
    preview:     str
    status:      str
    result_text: str = ""
    created_at:  str = ""
    expires_at:  str = ""


class ChatResponse(BaseModel):
    reply:           str
    agent_name:      str
    provider:        str
    latency_ms:      int
    collaborated:    bool = False
    step1_agent:     str | None = None
    step1_reply:     str | None = None
    step2_agent:     str | None = None
    step2_reply:     str | None = None
    pending_actions: list[PendingActionOut] = Field(default_factory=list)


class AuthMeResponse(BaseModel):
    user_id:  str
    is_owner: bool
    is_demo:  bool


class DemoAuthResponse(BaseModel):
    token:    str
    user_id:  str
    is_demo:  bool = True
    is_owner: bool = False


class HealthResponse(BaseModel):
    status:   str
    env:      str
    services: dict
