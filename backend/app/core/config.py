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

        # Deployment role: standalone (laptop, everything local) | edge (classroom device that
        # captures and syncs to a central server) | server (central API, no cameras)
        RUN_MODE: str = "standalone"
        DEVICE_ID: str = "edge-01"
        SYNC_SERVER_URL: str = ""
        SYNC_USERNAME: str = ""
        SYNC_PASSWORD: str = ""
        SYNC_INTERVAL_SECONDS: int = 30
        SYNC_BATCH_SIZE: int = 100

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
            # SEC-03: Block startup in production if secret key is the insecure default
            if (
                self.APP_ENV.lower() == "production"
                and self.SECRET_KEY == "change-this-secret-key-in-production"
            ):
                raise ValueError(
                    "Insecure SECRET_KEY: Default secret key cannot be used in production environment."
                )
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

        # Deployment role: standalone (laptop, everything local) | edge (classroom device that
        # captures and syncs to a central server) | server (central API, no cameras)
        RUN_MODE: str = "standalone"
        DEVICE_ID: str = "edge-01"
        SYNC_SERVER_URL: str = ""
        SYNC_USERNAME: str = ""
        SYNC_PASSWORD: str = ""
        SYNC_INTERVAL_SECONDS: int = 30
        SYNC_BATCH_SIZE: int = 100

        # First-run admin bootstrap (only used when the users table is empty)
        FIRST_ADMIN_USERNAME: str = ""
        FIRST_ADMIN_PASSWORD: str = ""
        FIRST_ADMIN_EMAIL: str = ""
        FIRST_ADMIN_FULL_NAME: str = "System Administrator"

        @model_validator(mode="after")
        def validate_production_secret(self):
            # SEC-03: Block startup in production if secret key is the insecure default
            if (
                self.APP_ENV.lower() == "production"
                and self.SECRET_KEY == "change-this-secret-key-in-production"
            ):
                raise ValueError(
                    "Insecure SECRET_KEY: Default secret key cannot be used in production environment."
                )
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
