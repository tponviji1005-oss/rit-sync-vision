"""
RIT Sync Vision - Core Configuration Settings
"""

import os
from pathlib import Path
from typing import Optional
from pydantic import model_validator

# Path to the repository root where .env is located
ROOT_DIR = Path(__file__).resolve().parent.parent.parent.parent
ENV_FILE = ROOT_DIR / ".env"

DEFAULT_SECRET_KEY = "change-this-secret-key-in-production"


def production_problems(cfg) -> list:
    """Every reason this configuration is unsafe for APP_ENV=production (empty list = fine)."""
    if str(cfg.APP_ENV).lower() != "production":
        return []
    problems = []
    if cfg.SECRET_KEY == DEFAULT_SECRET_KEY:
        problems.append("Insecure SECRET_KEY: Default secret key cannot be used in production environment")
    elif len(cfg.SECRET_KEY) < 32:
        problems.append("SECRET_KEY must be at least 32 characters")
    if cfg.DEBUG:
        problems.append("DEBUG must be False")
    if cfg.CORS_ORIGINS.strip() in ("", "*"):
        problems.append("CORS_ORIGINS must list the web app origin(s), not '*'")
    if len(cfg.TEMPLATE_ENCRYPTION_KEY) < 32:
        problems.append("TEMPLATE_ENCRYPTION_KEY must be set (32+ characters) to protect face templates")
    if not cfg.DATABASE_URL:
        problems.append("DATABASE_URL must be set")
    if cfg.DEMO_MODE:
        problems.append("DEMO_MODE must be False: the laptop camera demo is not for production")
    return problems


try:
    from pydantic_settings import BaseSettings, SettingsConfigDict

    class Settings(BaseSettings):
        # Application Settings
        APP_ENV: str = "development"
        DEBUG: bool = True
        SECRET_KEY: str = "change-this-secret-key-in-production"

        # Server Settings
        BACKEND_HOST: str = "0.0.0.0"
        BACKEND_PORT: int = 8000

        # Database Settings
        DATABASE_URL: str = "sqlite:///./storage/database/rit_sync_vision.db"

        # Storage Paths
        STORAGE_DIR: str = "./storage"
        FACE_TEMPLATES_DIR: str = "./storage/face_templates"
        TEMP_DIR: str = "./storage/temporary"
        # Authorized recorded clips a capture may read (inputs; never written by the system)
        RECORDINGS_DIR: str = "./recordings"

        # AI Engine / Camera Configuration
        CAMERA_RTSP_STREAM_URL: str = ""
        CONFIDENCE_THRESHOLD: float = 0.65
        DETECTION_MODEL_PATH: str = "ai_engine/models/"
        # HAL: default capture source when neither the request nor the classroom names one
        # (0 = laptop webcam, rtsp://..., csi://0?platform=pi, synthetic, sim://...)
        CAMERA_URI: str = "0"
        # Capture light: log | none | gpio:<pin> | sysfs:<path>
        CAPTURE_INDICATOR: str = "log"

        # Security
        ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # one school day
        CORS_ORIGINS: str = "*"  # comma-separated origins; "*" is refused in production
        TEMPLATE_ENCRYPTION_KEY: str = ""  # face template AES key material; required in production
        LOGIN_MAX_FAILURES: int = 5
        LOGIN_LOCKOUT_MINUTES: int = 15

        # Deployment role: standalone (laptop, everything local) | edge (classroom device that
        # captures and syncs to a central server) | server (central API, no cameras)
        RUN_MODE: str = "standalone"
        DEVICE_ID: str = "edge-01"
        SYNC_SERVER_URL: str = ""
        SYNC_USERNAME: str = ""
        SYNC_PASSWORD: str = ""
        SYNC_INTERVAL_SECONDS: int = 30
        SYNC_BATCH_SIZE: int = 100

        # Laptop camera demo dashboard (software-only demo; refused when APP_ENV=production).
        # DEMO_USERNAME is a teacher-role account that sees only the Demo dashboard; it is created
        # at startup when DEMO_MODE is on and DEMO_PASSWORD is set.
        DEMO_MODE: bool = False
        DEMO_USERNAME: str = "demo"
        DEMO_PASSWORD: str = ""

        # First-run admin bootstrap (only used when the users table is empty)
        FIRST_ADMIN_USERNAME: str = ""
        FIRST_ADMIN_PASSWORD: str = ""
        FIRST_ADMIN_EMAIL: str = ""
        FIRST_ADMIN_FULL_NAME: str = "System Administrator"

        model_config = SettingsConfigDict(
            env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
            env_file_encoding="utf-8",
            extra="ignore",
        )

        @model_validator(mode="after")
        def validate_production_secret(self):
            # SEC-03: refuse to start in production with any unsafe setting
            problems = production_problems(self)
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
            return self

except ImportError:
    from pydantic import BaseModel

    class Settings(BaseModel):
        # Application Settings
        APP_ENV: str = "development"
        DEBUG: bool = True
        SECRET_KEY: str = "change-this-secret-key-in-production"

        # Server Settings
        BACKEND_HOST: str = "0.0.0.0"
        BACKEND_PORT: int = 8000

        # Database Settings
        DATABASE_URL: str = "sqlite:///./storage/database/rit_sync_vision.db"

        # Storage Paths
        STORAGE_DIR: str = "./storage"
        FACE_TEMPLATES_DIR: str = "./storage/face_templates"
        TEMP_DIR: str = "./storage/temporary"
        # Authorized recorded clips a capture may read (inputs; never written by the system)
        RECORDINGS_DIR: str = "./recordings"

        # AI Engine / Camera Configuration
        CAMERA_RTSP_STREAM_URL: str = ""
        CONFIDENCE_THRESHOLD: float = 0.65
        DETECTION_MODEL_PATH: str = "ai_engine/models/"
        # HAL: default capture source when neither the request nor the classroom names one
        # (0 = laptop webcam, rtsp://..., csi://0?platform=pi, synthetic, sim://...)
        CAMERA_URI: str = "0"
        # Capture light: log | none | gpio:<pin> | sysfs:<path>
        CAPTURE_INDICATOR: str = "log"

        # Security
        ACCESS_TOKEN_EXPIRE_MINUTES: int = 480  # one school day
        CORS_ORIGINS: str = "*"  # comma-separated origins; "*" is refused in production
        TEMPLATE_ENCRYPTION_KEY: str = ""  # face template AES key material; required in production
        LOGIN_MAX_FAILURES: int = 5
        LOGIN_LOCKOUT_MINUTES: int = 15

        # Deployment role: standalone (laptop, everything local) | edge (classroom device that
        # captures and syncs to a central server) | server (central API, no cameras)
        RUN_MODE: str = "standalone"
        DEVICE_ID: str = "edge-01"
        SYNC_SERVER_URL: str = ""
        SYNC_USERNAME: str = ""
        SYNC_PASSWORD: str = ""
        SYNC_INTERVAL_SECONDS: int = 30
        SYNC_BATCH_SIZE: int = 100

        # Laptop camera demo dashboard (software-only demo; refused when APP_ENV=production).
        # DEMO_USERNAME is a teacher-role account that sees only the Demo dashboard; it is created
        # at startup when DEMO_MODE is on and DEMO_PASSWORD is set.
        DEMO_MODE: bool = False
        DEMO_USERNAME: str = "demo"
        DEMO_PASSWORD: str = ""

        # First-run admin bootstrap (only used when the users table is empty)
        FIRST_ADMIN_USERNAME: str = ""
        FIRST_ADMIN_PASSWORD: str = ""
        FIRST_ADMIN_EMAIL: str = ""
        FIRST_ADMIN_FULL_NAME: str = "System Administrator"

        @model_validator(mode="after")
        def validate_production_secret(self):
            # SEC-03: refuse to start in production with any unsafe setting
            problems = production_problems(self)
            if problems:
                raise ValueError("Unsafe production configuration: " + "; ".join(problems))
            return self

        def __init__(self, **kwargs):
            data = {}
            if ENV_FILE.exists():
                try:
                    from dotenv import dotenv_values
                    env_vals = dotenv_values(str(ENV_FILE))
                    for k, v in env_vals.items():
                        if v is not None:
                            data[k] = v
                except Exception:
                    pass

            for k in type(self).model_fields.keys():
                if k in os.environ:
                    data[k] = os.environ[k]

            data.update(kwargs)
            super().__init__(**data)


settings = Settings()
