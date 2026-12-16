from typing import Any

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException


class APIError(HTTPException):
    def __init__(
        self, status: int, code: str, message: str, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(status_code=status)
        self.code = code
        self.message = message
        self.details = details


def error_response(
    request: Request,
    status: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    request_id = request.state.request_id
    error: dict[str, Any] = {"code": code, "message": message, "request_id": request_id}
    if details:
        error["details"] = details
    return JSONResponse(
        status_code=status,
        content={"error": error},
        headers={"X-Request-ID": request_id},
    )


async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    if isinstance(exc, APIError):
        response = error_response(request, exc.status_code, exc.code, exc.message, exc.details)
        if exc.headers:
            response.headers.update(exc.headers)
        return response
    codes = {404: "not_found", 405: "method_not_allowed", 401: "unauthorized", 403: "forbidden"}
    messages = {
        404: "Không tìm thấy tài nguyên.",
        405: "Phương thức không được hỗ trợ.",
        401: "Vui lòng đăng nhập.",
        403: "Bạn không có quyền thực hiện thao tác này.",
    }
    response = error_response(
        request,
        exc.status_code,
        codes.get(exc.status_code, "http_error"),
        messages.get(exc.status_code, "Không thể thực hiện yêu cầu."),
    )
    if exc.headers:
        response.headers.update(exc.headers)
    return response


async def validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(request, 422, "validation_error", "Dữ liệu yêu cầu không hợp lệ.")


async def related_data_conflict(
    request: Request, exc: IntegrityError | StaleDataError
) -> JSONResponse:
    if isinstance(exc, IntegrityError):
        # psycopg 3 exposes sqlstate; psycopg 2 uses pgcode. Other integrity
        # failures must continue through their existing handlers / 500 fallback.
        code = getattr(exc.orig, "sqlstate", None) or getattr(exc.orig, "pgcode", None)
        if code != "23503":
            raise exc
    # get_db rolls back the failed transaction before exception handlers run.
    return error_response(
        request, 409, "conflict", "Dữ liệu liên quan vừa thay đổi. Vui lòng tải lại trang."
    )


async def invalid_data(request: Request, exc: DataError) -> JSONResponse:
    # get_db rolls back SQLAlchemy errors before exception handlers run.
    return error_response(request, 422, "validation_error", "Dữ liệu không hợp lệ.")
