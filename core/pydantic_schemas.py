import math
import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from core.config import settings

ALLOWED_OVERPASS_CATEGORIES = settings.maps.allowed_categories
SESSION_ID_PATTERN = settings.auth.session_id_pattern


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
    max_results: int = Field(default_factory=lambda: settings.google.gmail_default_max_results)
    query:       str = ""

    @field_validator("max_results")
    @classmethod
    def validate_max_results(cls, v):
        cap = settings.google.gmail_max_results_cap
        if v < 1 or v > cap:
            raise ValueError(f"max_results must be 1-{cap}, got: {v}")
        return v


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
        max_h = settings.google.calendar_max_duration_hours
        if v < 1 or v > max_h:
            raise ValueError(f"Duration must be 1-{max_h} hours, got: {v}")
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
    days_ahead: int = Field(default_factory=lambda: settings.google.calendar_default_days_ahead)

    @field_validator("days_ahead")
    @classmethod
    def validate_days(cls, v):
        max_days = settings.google.calendar_max_days_ahead
        if v < 1 or v > max_days:
            raise ValueError(f"days_ahead must be 1-{max_days}, got: {v}")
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
    category: str = "tourism"

    @field_validator("category")
    @classmethod
    def validate_category(cls, v):
        allowed = settings.maps.allowed_categories
        if v not in allowed:
            raise ValueError(f"Category must be one of {allowed}, got: {v}")
        return v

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
    session_id: str = "default"
    timezone:   str | None = None

    @field_validator("session_id")
    @classmethod
    def session_id_valid(cls, v):
        if not re.fullmatch(settings.auth.session_id_pattern, v):
            raise ValueError("Invalid session_id format")
        return v

    @field_validator("message")
    @classmethod
    def message_valid(cls, v):
        s = v.strip()
        if not s:
            raise ValueError("Message cannot be empty")
        max_len = settings.guardrails.max_message_length
        if len(s) > max_len:
            raise ValueError(f"Message too long (max {max_len} chars)")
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


class AgentMetaOut(BaseModel):
    key:         str
    label:       str
    icon:        str
    description: str


class ModelsMetaOut(BaseModel):
    groq_model:             str
    gemini_model:           str
    gemini_embedding_model: str


class LimitsMetaOut(BaseModel):
    max_message_length:        int
    ui_max_messages:           int
    rate_limit_max_per_hour:   int
    rate_limit_window_seconds: int
    pagination_default_limit:  int
    pagination_max_limit:      int
    pending_action_ttl_minutes: int


class FeaturesMetaOut(BaseModel):
    demo_mode:          bool
    guest_demo_enabled: bool


class LinksMetaOut(BaseModel):
    github_url:   str = ""
    linkedin_url: str = ""
    contact_url:  str = ""


class MetaResponse(BaseModel):
    app_name:         str
    app_description:  str
    app_version:      str
    app_tagline:      str
    agents:           list[AgentMetaOut]
    modes:            list[str]
    timezones:        list[str]
    default_timezone: str
    models:           ModelsMetaOut
    limits:           LimitsMetaOut
    features:         FeaturesMetaOut
    links:            LinksMetaOut
