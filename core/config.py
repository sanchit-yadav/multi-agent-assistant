from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")
    groq_api_key:               str
    gemini_api_key:             str
    tavily_api_key:             str
    langsmith_api_key:          str   = ""
    langsmith_project:          str   = "multi-agent-assistant"
    langfuse_public_key:        str   = ""
    langfuse_secret_key:        str   = ""
    langfuse_host:              str   = "http://localhost:3000"
    supabase_url:               str   = ""
    supabase_key:               str   = ""
    database_url:               str   = "sqlite+aiosqlite:///./agent.db"
    redis_url:                  str   = "redis://localhost:6379/0"
    qdrant_url:                 str   = "http://localhost:6333"
    qdrant_collection:          str   = "agent_memory_v2_gemini_emb2_768"
    qdrant_vector_size:         int   = 768
    qdrant_score_threshold:     float = 0.70
    app_env:                    str   = "development"
    app_secret_key:             str   = "change-me"
    demo_mode:                  bool  = True
    allow_public_demo:          bool  = True
    user_tokens:                str   = ""
    owner_user_id:              str   = ""
    cors_origins:               str   = "http://localhost:8501,http://127.0.0.1:8501"
    trusted_proxies:            str   = ""
    pending_action_ttl_minutes: int   = 15
    log_retention_days:         int   = 30
    default_timezone:           str   = "Asia/Kolkata"
    osm_user_agent:             str   = "MultiAgentPersonalAssistant/2.0 (https://github.com/sanchit-yadav/multi-agent-assistant)"
    groq_model:                 str   = "openai/gpt-oss-120b"
    gemini_model:               str   = "gemini-3.5-flash-lite"
    gemini_embedding_model:     str   = "gemini-embedding-2"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def is_development(self) -> bool:
        return self.app_env in ("development", "test")


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
