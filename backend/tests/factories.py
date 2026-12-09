"""
Test data factories shared by the HTTP-level tests (fastapi.testclient.TestClient).
Every call uses a unique suffix, so tests never collide in the shared in-memory database.
"""

import uuid

from backend.app.core.security import create_access_token
from backend.app.modules.classrooms.repository import classroom_repository
from backend.app.modules.subjects.repository import subject_repository
from backend.app.modules.users.models import UserRole
from backend.app.modules.users.schemas import UserCreate
from backend.app.modules.users.service import user_service

PASSWORD = "TestPassword123!"


def unique(prefix: str) -> str:
    return f"{prefix}{uuid.uuid4().hex[:8]}"


def make_user(db, role: UserRole = UserRole.TEACHER):
    name = unique(f"{role.value}_")
    user = user_service.create_user(
        db,
        UserCreate(
            email=f"{name}@test.rit.edu",
            username=name,
            full_name=f"Test {role.value.title()}",
            password=PASSWORD,
            role=role,
        ),
    )
    token = create_access_token(data={"sub": name, "role": role.value})
    return user, {"Authorization": f"Bearer {token}"}


def make_classroom(db):
    return classroom_repository.create(
        db,
        {"room_number": unique("RM-"), "name": "Test Room", "capacity": 40, "is_active": True},
    )


def make_subject(db):
    return subject_repository.create(
        db,
        {"subject_code": unique("SUB-"), "name": "Test Subject", "department": "CSE", "is_active": True},
    )


def start_session(client, headers, classroom_id: int, subject_id: int) -> dict:
    resp = client.post(
        "/api/v1/sessions/",
        json={"classroom_id": classroom_id, "subject_id": subject_id},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()
