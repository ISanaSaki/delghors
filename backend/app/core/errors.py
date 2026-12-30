import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

_ERROR_DESCRIPTIONS = {
    400: "The request body is malformed.",
    401: "Authentication is required or the session is invalid.",
    403: "The authenticated actor is not allowed to perform this action.",
    404: "The requested resource is not available.",
    409: "The request conflicts with the current resource state.",
    422: "The request fields are invalid.",
    429: "The request rate limit was exceeded.",
    500: "An unexpected server error occurred.",
}

_GENERIC_MESSAGES: dict[int, tuple[str, str]] = {
    400: ("bad_request", "درخواست نامعتبر است."),
    401: ("unauthorized", "برای این کار باید دوباره وارد شوید."),
    403: ("forbidden", "اجازه‌ی این کار را ندارید."),
    404: ("not_found", "مورد درخواستی پیدا نشد."),
    405: ("method_not_allowed", "این روش درخواست پشتیبانی نمی‌شود."),
    409: ("conflict", "این درخواست با وضعیت فعلی سازگار نیست."),
    429: ("rate_limited", "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید."),
}


class ErrorDetail(BaseModel):
    code: str = Field(
        description="Stable machine-readable error code.",
        examples=[
            "unauthorized",
            "forbidden",
            "not_found",
            "profile_not_active",
            "duplicate_schedule",
            "duplicate_today_warning",
            "logout_confirmation_required",
            "dose_not_due",
            "dose_not_found",
            "validation_error",
        ],
    )
    message: str
    details: Any


class ErrorEnvelope(BaseModel):
    error: ErrorDetail


def error_responses(*status_codes: int) -> dict[int, dict[str, Any]]:
    return {
        status_code: {
            "model": ErrorEnvelope,
            "description": _ERROR_DESCRIPTIONS[status_code],
        }
        for status_code in status_codes
    }


_FIELD_MESSAGES: dict[str, str] = {
    "missing": "این فیلد الزامی است.",
    "string_type": "مقدار باید متن باشد.",
    "int_type": "مقدار باید عدد صحیح باشد.",
    "int_parsing": "مقدار باید عدد صحیح باشد.",
    "bool_type": "مقدار باید درست یا نادرست باشد.",
    "bool_parsing": "مقدار باید درست یا نادرست باشد.",
    "list_type": "مقدار باید فهرست باشد.",
    "json_invalid": "ساختار JSON نامعتبر است.",
    "invalid_username": (
        "نام کاربری باید ۳ تا ۳۲ نویسه و شامل حروف کوچک انگلیسی، عدد، "
        "نقطه، خط تیره یا زیرخط باشد."
    ),
    "invalid_display_name": "نام نمایشی باید بین ۱ تا ۸۰ نویسه باشد.",
    "invalid_password": "رمز عبور باید بین ۸ تا ۱۲۸ نویسه باشد.",
    "invalid_elder_display_name": "نام نمایشی باید بین ۱ تا ۸۰ نویسه باشد.",
    "invalid_timezone": "منطقه‌ی زمانی باید یک نام معتبر IANA باشد.",
    "invalid_dose_window": "پنجره‌ی زمانی دوز باید بین ۱۵ تا ۲۴۰ دقیقه باشد.",
    "invalid_snooze": "مدت «بعداً» باید بین ۵ تا ۶۰ دقیقه باشد.",
    "invalid_snooze_window": "مدت «بعداً» باید کمتر از پنجره‌ی زمانی دوز باشد.",
    "invalid_pill_box_size": "اندازه‌ی جعبه باید ۲، ۴ یا ۶ باشد.",
    "invalid_doctor_name": "نام پزشک باید بین ۱ تا ۱۲۰ نویسه باشد.",
    "invalid_specialty": "تخصص باید حداکثر ۱۲۰ نویسه باشد.",
    "invalid_location": "نشانی باید حداکثر ۲۰۰ نویسه باشد.",
    "invalid_appointment_datetime": (
        "زمان نوبت باید تاریخ و زمان معتبر همراه با منطقه‌ی زمانی باشد."
    ),
    "invalid_appointment_notes": "توضیحات نوبت باید حداکثر ۱۰۰۰ نویسه باشد.",
    "invalid_medication_name": "نام دارو باید بین ۱ تا ۱۲۰ نویسه باشد.",
    "invalid_medication_notes": "توضیحات دارو باید حداکثر ۱۰۰۰ نویسه باشد.",
    "invalid_dose_amount": "مقدار دوز باید بین ۱ تا ۸۰ نویسه باشد.",
    "invalid_time": "زمان باید به قالب HH:MM باشد.",
    "invalid_times": ("زمان‌ها باید بین ۱ تا ۱۲ مقدار یکتا و به قالب HH:MM باشند."),
    "invalid_weekdays": (
        "روزهای هفته باید فهرستی یکتا و غیرخالی از اعداد ۱ تا ۷ باشند."
    ),
    "invalid_start_date": "تاریخ شروع باید تاریخ معتبر YYYY-MM-DD باشد.",
    "invalid_date_range": "تاریخ پایان باید برابر یا بعد از تاریخ شروع باشد.",
    "date_parsing": "تاریخ باید به قالب YYYY-MM-DD باشد.",
    "date_from_datetime_parsing": "تاریخ باید به قالب YYYY-MM-DD باشد.",
    "date_type": "تاریخ باید به قالب YYYY-MM-DD باشد.",
    "literal_error": "مقدار باید یکی از گزینه‌های مجاز باشد.",
}


class AppError(Exception):
    """Business or authorization error returned through the unified envelope."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


def error_response(
    status_code: int,
    code: str,
    message: str,
    details: Any = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message, "details": details}},
        headers=headers,
    )


def _field_name(location: tuple[Any, ...]) -> str:
    parts = [str(part) for part in location if part not in ("body", "query", "path")]
    return ".".join(parts) if parts else "body"


def _validation_details(exc: RequestValidationError) -> list[dict[str, str]]:
    details: list[dict[str, str]] = []
    for error in exc.errors():
        error_type = str(error.get("type", "value_error"))
        field = (
            "body"
            if error_type == "json_invalid"
            else _field_name(tuple(error.get("loc", ())))
        )
        details.append(
            {
                "field": field,
                "code": error_type,
                "message": _FIELD_MESSAGES.get(error_type, "مقدار نامعتبر است."),
            }
        )
    return details


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return error_response(
            exc.status_code, exc.code, exc.message, exc.details, exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = _validation_details(exc)
        is_malformed_json = any(
            error.get("type") == "json_invalid" for error in exc.errors()
        )
        if is_malformed_json:
            return error_response(
                400, "validation_error", "ساختار درخواست نامعتبر است.", details
            )
        return error_response(
            422, "validation_error", "اطلاعات واردشده معتبر نیست.", details
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code, message = _GENERIC_MESSAGES.get(
            exc.status_code, ("http_error", "خطایی در پردازش درخواست رخ داد.")
        )
        details: Any = None
        if isinstance(exc.detail, dict):
            code = str(exc.detail.get("code", code))
            message = str(exc.detail.get("message", message))
            details = exc.detail.get("details")
        elif isinstance(exc.detail, str) and exc.status_code not in _GENERIC_MESSAGES:
            message = exc.detail
        return error_response(exc.status_code, code, message, details, exc.headers)

    @app.exception_handler(Exception)
    async def handle_unexpected_error(
        _request: Request, exc: Exception
    ) -> JSONResponse:
        logger.error("Unhandled server error (%s)", type(exc).__name__)
        return error_response(500, "internal_error", "خطای داخلی سرور.")
