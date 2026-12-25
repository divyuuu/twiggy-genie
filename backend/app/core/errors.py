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
