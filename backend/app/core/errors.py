class AppError(Exception):
    """An expected failure. REST and MCP both show the code, message and hint to the caller.

    details holds values a program needs, so that nobody has to read them out of the message.
    """

    def __init__(self, code: str, message: str, hint: str = "", **details: object) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.details = details

    def as_dict(self) -> dict:
        """The one format every error has, over REST and MCP."""
        error = {"code": self.code, "message": self.message, "hint": self.hint}
        if self.details:
            error["details"] = self.details
        return {"error": error}


def invalid_input(problems: list[tuple[tuple, str]], hint: str = "") -> AppError:
    """Name each bad field and say what is wrong. Never repeat a value: it could be a password."""
    lines = [
        f"{'.'.join(str(part) for part in field) or 'request'}: {message}"
        for field, message in problems
    ]
    return AppError("INVALID_INPUT", "; ".join(lines), hint)
