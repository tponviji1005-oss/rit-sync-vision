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

# CORS setup
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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
