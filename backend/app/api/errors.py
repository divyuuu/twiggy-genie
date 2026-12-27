from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.errors import AppError, invalid_input

# Every other code is a 422.
STATUS = {
    "UNAUTHENTICATED": 401,
    "INVALID_CREDENTIALS": 401,
    "NOT_FOUND": 404,
    "EMAIL_TAKEN": 409,
    "PROFILE_INCOMPLETE": 409,
    "DIFFERENT_RESTAURANT": 409,
    "APPROVAL_REQUIRED": 409,
    "CONFIRMATION_INVALID": 409,
    "CONFIRMATION_EXPIRED": 409,
    "CONFIRMATION_USED": 409,
    "CART_CHANGED": 409,
    "CANNOT_CANCEL": 409,
    "BUSY": 409,
    "CHOICE_CLOSED": 409,
    "RATE_LIMITED": 429,
}


async def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    return JSONResponse(error.as_dict(), status_code=STATUS.get(error.code, 422))


async def handle_validation_error(
    request: Request, error: RequestValidationError
) -> JSONResponse:
    # The first part of loc only says "body" or "query".
    problems = [(e["loc"][1:], e["msg"]) for e in error.errors()]
    return await handle_app_error(request, invalid_input(problems))


def add_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
