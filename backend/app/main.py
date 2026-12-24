import hmac
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from app.config import settings
from app.routers import workspaces
from app.services.upstream import UpstreamError

logger = logging.getLogger("vimed")


@asynccontextmanager
async def lifespan(app):
    if not settings.API_KEY:
        logger.warning("API_KEY chưa được đặt. Chỉ dùng ViMed trên máy cá nhân.")
    yield


app = FastAPI(title="ViMed", lifespan=lifespan)


@app.middleware("http")
async def protect_api(request: Request, call_next):
    if request.url.path.startswith("/api/v1/") or request.url.path == "/api/v1":
        key = request.headers.get("X-API-Key", "")
        if settings.API_KEY and not hmac.compare_digest(key.encode(), settings.API_KEY.encode()):
            return JSONResponse({"error": {"code": "unauthorized", "message": "Không được phép truy cập"}}, status_code=401)
        if request.method in {"POST", "PUT", "PATCH"}:
            limit = settings.MAX_UPLOAD_BYTES + 65536
            body = bytearray()
            async for chunk in request.stream():
                body.extend(chunk)
                if len(body) > limit:
                    return JSONResponse({"error": {"message": "Dữ liệu quá lớn"}}, status_code=413)
            request._body = bytes(body)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.CORS_ORIGINS.split(",") if origin.strip() and origin.strip() != "*"],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Content-Type", "X-API-Key"],
)
app.include_router(workspaces.router)


@app.exception_handler(HTTPException)
async def http_error_handler(request, exc):
    detail = ({"message": "Lỗi nội bộ dịch vụ"} if exc.status_code >= 500 else
              exc.detail if isinstance(exc.detail, dict) else {"message": str(exc.detail)})
    return JSONResponse({"error": detail}, status_code=exc.status_code)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc):
    return JSONResponse({"error": {"message": "Dữ liệu yêu cầu không hợp lệ"}}, status_code=422)


@app.exception_handler(UpstreamError)
async def upstream_error_handler(request, exc):
    # 503 rather than 502: a proxy in front of the app may replace the body of a 502
    return JSONResponse({"error": {"code": "upstream_error", "message": str(exc)}}, status_code=503)


@app.exception_handler(Exception)
async def internal_error_handler(request, exc):
    logger.error("Lỗi xử lý yêu cầu (%s)", type(exc).__name__)
    return JSONResponse({"error": {"message": "Lỗi nội bộ dịch vụ"}}, status_code=500)


@app.get("/health")
async def health():
    return {"status": "ok"}
