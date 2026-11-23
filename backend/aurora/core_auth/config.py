"""First-admin bootstrap settings (AURORA_BOOTSTRAP_ADMIN_*). The password is never logged."""

from __future__ import annotations

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class BootstrapSettings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AURORA_BOOTSTRAP_ADMIN_", env_file=(".env", "../.env"),
                                      extra="ignore")

    email: str | None = None
    password: SecretStr | None = None
    name: str = "Administrator"
    tenant: str = "Aurora"

    @property
    def configured(self) -> bool:
        return bool(self.email and self.password)
