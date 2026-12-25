from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import AppError

# Every other code is a 422.
STATUS = {
    "UNAUTHENTICATED": 401,
    "INVALID_CREDENTIALS": 401,
    "NOT_FOUND": 404,
    "EMAIL_TAKEN": 409,
    "PROFILE_INCOMPLETE": 409,
}


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    body = {"code": error.code, "message": error.message, "hint": error.hint}
    return JSONResponse({"error": body}, status_code=STATUS.get(error.code, 422))


async def handle_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    # FastAPI's default reply repeats the input, which could be a password.
    problems = [
        f"{'.'.join(str(part) for part in e['loc'][1:]) or 'request'}: {e['msg']}"
        for e in error.errors()
    ]
    return await handle_app_error(request, AppError("INVALID_INPUT", "; ".join(problems)))


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
