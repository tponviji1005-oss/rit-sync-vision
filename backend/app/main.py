"""
RIT Sync Vision - Backend Application Entry Point
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from backend.app.modules.ai_processing.router import router as ai_router

from backend.app.core.config import settings
from backend.app.api.v1.api import api_router
from backend.app.core.bootstrap import run_startup_bootstrap


@asynccontextmanager
async def lifespan(_app: FastAPI):
    run_startup_bootstrap()
    if settings.RUN_MODE.lower() == "edge":
        from backend.app.modules.edge_sync.client import sync_worker

        sync_worker.start()
    yield
    if settings.RUN_MODE.lower() == "edge":
        from backend.app.modules.edge_sync.client import sync_worker

        sync_worker.stop()


app = FastAPI(
    title="RIT Sync Vision API",
    description="Vision-based Automated Attendance and Synchronization System",
    version="0.1.0",
    debug=settings.DEBUG,
    lifespan=lifespan,
)

# CORS: the web app normally calls the API on its own origin (dev proxy or reverse proxy).
# CORS_ORIGINS lists any other allowed origins; "*" (development only) never sends credentials.
_origins = [o.strip() for o in settings.CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins or ["*"],
    allow_credentials="*" not in _origins,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cache-Control", "no-store")
    return response

# Mount versioned API router (/api/v1)
app.include_router(api_router, prefix="/api/v1")

# Mount AI Engine router (/api/v1/ai)
app.include_router(ai_router)


# Preserved root health check for backwards compatibility
@app.get("/health", tags=["Health"])
async def health_check():
    return {"status": "ok", "service": "rit-sync-vision-backend"}


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "backend.app.main:app",
        host=settings.BACKEND_HOST,
        port=settings.BACKEND_PORT,
        reload=settings.DEBUG,
    )
