"""Configuration settings"""
import os
from pydantic_settings import BaseSettings
from pydantic import field_validator
from functools import lru_cache
from typing import Optional


class Settings(BaseSettings):
    # Database
    database_url: str = ""
    
    # "local" (default) or "production". Production enforces webhook signatures and real secrets.
    mode: str = "local"

    # App Secret
    secret_key: str = "change-me-in-production"
    
    # Auth0
    auth0_client_id: str = ""
    auth0_client_secret: str = ""
    auth0_domain: str = ""
    auth0_redirect_uri: str = ""
    auth0_redirect_url: str = ""
    
    # WhatsApp
    whatsapp_verify_token: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_app_secret: str = ""  # Meta App Secret, used to verify X-Hub-Signature-256
    
    # Redis
    redis_url: str = "redis://localhost:6379"
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str = ""
    session_cache_ttl: int = 3600

    # Running behind an AWS load balancer instead of nginx (deploy/aws)
    behind_alb: bool = False
    strip_path_prefix: str = ""  # "/api" behind the load balancer

    # Limits
    rate_limit_per_minute: int = 100          # API requests per user (or IP when logged out)
    whatsapp_rate_limit_per_minute: int = 30  # WhatsApp messages per phone number
    web_chat_rate_limit_per_minute: int = 20  # web chat messages per user
    audit_retention_days: int = 365           # the database refuses to delete newer entries
    conversation_retention_days: int = 365
    
    # Composio
    composio_api_key: str = ""

    # AI Models & Providers
    # Supported providers: "bedrock", "google", "claude", "openai"
    model_provider: str = "bedrock"
    model_id: str = ""

    # Google API (Gemini)
    gemini_api_key: str = ""
    google_api_key: str = ""

    # Anthropic API (Claude)
    anthropic_api_key: str = ""
    claude_api_key: str = ""

    # OpenAI API (GPT)
    openai_api_key: str = ""

    # AWS (Bedrock & S3 Sessions)
    aws_region: str = "ap-south-1"
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    
    # Agent Session Storage
    agent_session_type: str = "file"  # file, s3
    agent_session_dir: str = "/tmp/agent_sessions"
    s3_session_bucket: str = "agent-sessions"
    s3_session_prefix: str = "whatsapp-agent/"
    
    # Mem0
    mem0_api_key: str = ""

    @field_validator("redis_url", mode="before")
    @classmethod
    def sanitize_redis_url(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().strip('"').strip("'")
            if v.startswith("redis-cli -u "):
                v = v.removeprefix("redis-cli -u ").strip().strip('"').strip("'")
        return v

    @field_validator("model_provider", mode="before")
    @classmethod
    def sanitize_model_provider(cls, v: str) -> str:
        if isinstance(v, str):
            v = v.strip().strip('"').strip("'").lower()
            if v in ("nova", "bedrock", "aws", "aws_bedrock", "amazon"):
                return "bedrock"
            if v in ("google", "gemini", "google_genai", "google_ai"):
                return "google"
            if v in ("claude", "anthropic", "claude_ai"):
                return "claude"
            if v in ("openai", "gpt", "chatgpt"):
                return "openai"
        return v or "bedrock"

    @field_validator("model_id", mode="before")
    @classmethod
    def sanitize_model_id(cls, v: str) -> str:
        if isinstance(v, str):
            return v.strip().strip('"').strip("'")
        return v or ""

    @property
    def is_production(self) -> bool:
        return self.mode.strip().lower() == "production"

    def get_effective_model_id(self) -> str:
        """Returns the configured model_id or the optimal default for the provider."""
        provider = self.model_provider.lower()
        if self.model_id:
            m_id = self.model_id.lower()
            # Prevent accidental mismatch across providers
            is_bedrock_id = any(k in m_id for k in ["nova", "amazon", "apac.", "titan", "bedrock"])
            is_google_id = "gemini" in m_id
            is_claude_id = "claude" in m_id
            is_openai_id = any(k in m_id for k in ["gpt-", "o1-", "o3-", "chatgpt"])

            if provider == "bedrock" and (is_google_id or is_openai_id):
                pass
            elif provider == "google" and (is_bedrock_id or is_openai_id or is_claude_id):
                pass
            elif provider == "claude" and (is_bedrock_id or is_google_id or is_openai_id):
                pass
            elif provider == "openai" and (is_bedrock_id or is_google_id or is_claude_id):
                pass
            else:
                return self.model_id

        if provider == "bedrock":
            region = (self.aws_region or "ap-south-1").lower()
            if "ap-" in region or "apac" in region:
                return "apac.amazon.nova-pro-v1:0"
            return "amazon.nova-pro-v1:0"
        elif provider == "claude":
            return "claude-sonnet-4-5"
        elif provider == "openai":
            return "gpt-4o"
        return "gemini-3.5-flash-lite"
    
    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "extra": "ignore"  # Ignore extra env vars
    }


@lru_cache()
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
