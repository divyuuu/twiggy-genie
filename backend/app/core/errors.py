import traceback
from pathlib import Path

OUR_CODE = str(Path(__file__).resolve().parents[1])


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


def describe_crash(error: BaseException) -> str:
    """The type and place of an unexpected error, for the log.

    Never the message or the full trace: they can contain queries, tokens and what users wrote.
    """
    while isinstance(error, BaseExceptionGroup):
        error = error.exceptions[0]
    frames = traceback.extract_tb(error.__traceback__)
    if not frames:
        return type(error).__name__
    # The last line of our own code says more than a line inside a library.
    ours = [frame for frame in frames if frame.filename.startswith(OUR_CODE)]
    frame = (ours or frames)[-1]
    return f"{type(error).__name__} at {Path(frame.filename).name}:{frame.lineno}"
