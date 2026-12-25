class AppError(Exception):
    """An expected failure. REST and MCP both show the code, message and hint to the caller."""

    def __init__(self, code: str, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
