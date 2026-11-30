"""Safe HTTP boundary errors."""


class ApiError(Exception):
    status_code = 500
    code = "internal_error"


class AuthorizationError(ApiError):
    status_code = 403
    code = "forbidden"


class AuthenticationError(ApiError):
    status_code = 401
    code = "unauthorized"


class RateLimitExceeded(ApiError):
    status_code = 429
    code = "rate_limit_exceeded"


class RequestError(ApiError):
    status_code = 400
    code = "invalid_request"


class UnsupportedMediaType(ApiError):
    status_code = 415
    code = "unsupported_media_type"


class ServiceUnavailable(ApiError):
    status_code = 503
    code = "service_unavailable"
