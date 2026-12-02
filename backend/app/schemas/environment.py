from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.services.url_resolver import normalize_base_url


class EnvAuthExtractionItem(BaseModel):
    variable: str = Field(..., min_length=1, max_length=128)
    type: Literal["jsonpath", "regex", "xpath"] = "jsonpath"
    expression: str = Field(..., min_length=1, max_length=512)


class EnvAuthConfig(BaseModel):
    enabled: bool = False
    mode: Literal["http", "case"] = "http"
    login_case_id: int | None = None
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"] = "POST"
    url: str = Field(default="", max_length=2048)
    headers: dict[str, str] = Field(default_factory=dict)
    params: dict[str, str] = Field(default_factory=dict)
    body_type: Literal["none", "json", "form", "raw"] = "json"
    body: Any = None
    extractions: list[EnvAuthExtractionItem] = Field(default_factory=list, max_length=20)
    inject_header_name: str = Field(default="", max_length=128)
    inject_header_template: str = Field(default="", max_length=1024)
    persist_cookies: bool = True
    cache_ttl_seconds: int = Field(default=1800, ge=30, le=86400)
    timeout: int = Field(default=15, ge=1, le=60)


class EnvAuthCacheStatusOut(BaseModel):
    has_cache: bool = False
    updated_at: str | None = None
    expires_at: str | None = None
    expired: bool = True
    variable_keys: list[str] = Field(default_factory=list)
    cookie_names: list[str] = Field(default_factory=list)
    header_names: list[str] = Field(default_factory=list)


class EnvAuthRefreshOut(EnvAuthCacheStatusOut):
    status_code: int | None = None
    refreshed: bool = True


# -- Environment --
class EnvironmentCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=64)
    description: str | None = None
    base_url: str | None = Field(default=None, max_length=512)
    web_base_url: str | None = Field(default=None, max_length=512)
    auth_config: EnvAuthConfig | None = None
    project_id: int

    @field_validator("base_url", "web_base_url")
    @classmethod
    def validate_urls(cls, value: str | None) -> str | None:
        return normalize_base_url(value)


class EnvironmentUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=64)
    description: str | None = None
    base_url: str | None = Field(default=None, max_length=512)
    web_base_url: str | None = Field(default=None, max_length=512)
    auth_config: EnvAuthConfig | None = None

    @field_validator("base_url", "web_base_url")
    @classmethod
    def validate_urls(cls, value: str | None) -> str | None:
        return normalize_base_url(value)


class EnvironmentOut(BaseModel):
    id: int
    name: str
    description: str | None
    base_url: str | None = None
    web_base_url: str | None = None
    auth_config: dict[str, Any] | None = None
    auth_cache_status: EnvAuthCacheStatusOut | None = None
    project_id: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# -- EnvVariable --
class EnvVariableItem(BaseModel):
    key: str = Field(..., min_length=1, max_length=128, pattern=r"^[A-Za-z_][A-Za-z0-9_]*$")
    value: str = ""
    is_secret: bool = False


class EnvVariableOut(BaseModel):
    id: int
    key: str
    value: str
    is_secret: bool

    model_config = {"from_attributes": True}


class EnvVariableBatchSave(BaseModel):
    variables: list[EnvVariableItem] = Field(default=[], max_length=200)

    @model_validator(mode="after")
    def check_unique_keys(self):
        keys = [v.key for v in self.variables]
        if len(keys) != len(set(keys)):
            raise ValueError("变量名不能重复")
        return self
