from starlette.middleware.cors import CORSMiddleware
from starlette.types import Receive, Scope, Send


class RestCors(CORSMiddleware):
    """Lets our own website read the answers of the REST API in a browser.

    This is not what protects an account: every call still needs the user's token, and cookies are
    never used. /mcp is left out. Its SDK refuses every web page, and that must not change.
    """

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if path == "/health" or path.startswith("/api/"):
            await super().__call__(scope, receive, send)
        else:
            await self.app(scope, receive, send)
