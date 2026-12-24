from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Everything configurable comes from the environment. Missing secrets stop startup."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # Phase 0 placeholder. Per-user JWTs replace it in Phase 1.
    mcp_dev_token: str = Field(min_length=32)
    # Set automatically by Render, for example "twiggy-genie.onrender.com".
    render_external_hostname: str = ""
    extra_allowed_hosts: str = ""

    @property
    def public_url(self) -> str:
        if self.render_external_hostname:
            return f"https://{self.render_external_hostname}"
        return "http://127.0.0.1:8000"

    @property
    def allowed_hosts(self) -> list[str]:
        """Host headers /mcp answers to. The SDK rejects every other host with a 421."""
        hosts = ["127.0.0.1:*", "localhost:*"]
        if self.render_external_hostname:
            hosts.append(self.render_external_hostname)
        hosts += [h.strip() for h in self.extra_allowed_hosts.split(",") if h.strip()]
        return hosts


settings = Settings()
