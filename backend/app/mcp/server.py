import secrets

from mcp.server import MCPServer
from mcp.server.auth.provider import AccessToken, TokenVerifier
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl, BaseModel

from app.core.config import settings


class DevTokenVerifier(TokenVerifier):
    """Phase 0 placeholder: one shared token. Phase 1 replaces it with per-user JWTs."""

    async def verify_token(self, token: str) -> AccessToken | None:
        # Compare bytes: compare_digest raises on non-ASCII strings.
        if secrets.compare_digest(token.encode(), settings.mcp_dev_token.encode()):
            return AccessToken(token=token, client_id="dev", scopes=[])
        return None


mcp = MCPServer(
    "Twiggy Genie",
    token_verifier=DevTokenVerifier(),
    auth=AuthSettings(
        issuer_url=AnyHttpUrl(settings.public_url),
        resource_server_url=AnyHttpUrl(f"{settings.public_url}/mcp"),
        # Our verifier alone decides whether a token is ours.
        validate_token_resource=False,
    ),
)


class PingResult(BaseModel):
    reply: str


@mcp.tool()
async def ping(message: str) -> PingResult:
    """Check that the connection and the token work. Replies with the same message."""
    return PingResult(reply=f"pong: {message}")


# Serves exactly /mcp. Stateless, so a restart or a second instance loses nothing.
mcp_app = mcp.streamable_http_app(
    stateless_http=True,
    transport_security=TransportSecuritySettings(allowed_hosts=settings.allowed_hosts),
)
