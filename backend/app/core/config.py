from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Everything configurable comes from the environment. Missing secrets stop startup."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # The one shared bearer token /mcp accepts.
    mcp_dev_token: str = Field(min_length=32)
    # Set automatically by Render, for example "twiggy-genie.onrender.com".
    render_external_hostname: str = ""
    extra_allowed_hosts: str = ""
    # Signs the user tokens. Changing it logs everyone out.
    jwt_secret: str = Field(min_length=32)
    # An empty value turns geocoding off without a code change, as Nominatim's policy asks.
    nominatim_url: str = "https://nominatim.openstreetmap.org/search"
    nominatim_user_agent: str = "TwiggyGenie/1.0 (+https://github.com/divyuuu/twiggy-genie)"

    # Our assumptions.
    default_city: str = "Bengaluru"
    travel_speed_kmph: float = 25
    max_km_from_city_centre: float = 30
    token_lifetime_days: int = 30
    confirmation_minutes: int = 10
    # Demo timings: seconds after the order is placed.
    accepted_after_seconds: int = 20
    preparing_after_seconds: int = 60
    out_for_delivery_after_seconds: int = 150
    delivered_after_seconds: int = 300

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
