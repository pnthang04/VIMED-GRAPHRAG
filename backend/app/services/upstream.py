"""HTTP calls to outside services. Every failure becomes one error that is safe to show."""
import logging

import requests

logger = logging.getLogger("app")


class UpstreamError(Exception):
    """The message is for the user: it never holds a URL, a key or a response body."""


def upstream_error(reason) -> UpstreamError:
    logger.error("Dịch vụ bên ngoài lỗi (%s)", reason)
    if reason in (401, 402, 403):
        return UpstreamError("Dịch vụ mô hình từ chối yêu cầu (khóa hoặc số dư), vui lòng báo quản trị viên")
    return UpstreamError("Dịch vụ mô hình đang bận hoặc gián đoạn, vui lòng thử lại sau")


def check_payload(payload) -> dict:
    """OpenRouter can report an error inside a response with status 200."""
    if not isinstance(payload, dict):
        raise upstream_error("invalid response")
    if error := payload.get("error"):
        raise upstream_error(error.get("code") if isinstance(error, dict) else "unknown")
    return payload


def post(url: str, key: str, body: dict, timeout: int = 60, stream: bool = False) -> requests.Response:
    try:
        response = requests.post(url, headers={"Authorization": f"Bearer {key}"}, json=body,
                                 timeout=timeout, stream=stream)
    except requests.RequestException as exc:  # its text can hold the key, so keep only the type
        raise upstream_error(type(exc).__name__) from None
    if not response.ok:
        response.close()
        raise upstream_error(response.status_code)
    return response


def post_json(url: str, key: str, body: dict, timeout: int = 60) -> dict:
    try:
        payload = post(url, key, body, timeout).json()
    except ValueError:
        raise upstream_error("invalid response") from None
    return check_payload(payload)
