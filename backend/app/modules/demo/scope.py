"""
RIT Sync Vision - Keeping demo data apart from real classes.

The laptop camera demo runs the real pipeline and stores real sessions and records, so its data
is kept in its own space:

- the Demo classroom (room number DEMO) and Demo subject (code DEMO);
- Demo students, whose student IDs start with DEMO- (reserved for the demo).

Real sessions never see Demo students (roster, templates, review list), Demo sessions see only
Demo students, and the general lists (students, classrooms, subjects) never show demo entries.
These rules apply whether or not DEMO_MODE is on, so turning the demo off leaves no trace in
teacher views.
"""

from typing import Any, Iterable, List

from backend.app.core.config import settings

DEMO_ROOM_NUMBER = "DEMO"
DEMO_SUBJECT_CODE = "DEMO"
DEMO_STUDENT_PREFIX = "DEMO-"


def is_demo_student_id(student_id: str) -> bool:
    return str(student_id or "").upper().startswith(DEMO_STUDENT_PREFIX)


def is_demo_classroom(classroom: Any) -> bool:
    return str(getattr(classroom, "room_number", "") or "").upper() == DEMO_ROOM_NUMBER


def is_demo_subject(subject: Any) -> bool:
    return str(getattr(subject, "subject_code", "") or "").upper() == DEMO_SUBJECT_CODE


def is_demo_user(user: Any) -> bool:
    return bool(settings.DEMO_MODE and user is not None
                and getattr(user, "username", None) == settings.DEMO_USERNAME)


def can_use_demo(user: Any) -> bool:
    """The demo dashboard: the demo account, or an admin, and only with DEMO_MODE on."""
    if not settings.DEMO_MODE or user is None:
        return False
    role = getattr(getattr(user, "role", None), "value", getattr(user, "role", None))
    return is_demo_user(user) or role == "admin"


def is_demo_session(db: Any, session_obj: Any) -> bool:
    from backend.app.modules.classrooms.repository import classroom_repository

    classroom = classroom_repository.get_by_id(db, id=session_obj.classroom_id)
    return classroom is not None and is_demo_classroom(classroom)


def students_for_session(db: Any, session_obj: Any, students: Iterable[Any]) -> List[Any]:
    """Demo session -> Demo students only; any other session -> no Demo students."""
    demo = is_demo_session(db, session_obj)
    return [s for s in students if is_demo_student_id(s.student_id) == demo]


def templates_for_session(db: Any, session_obj: Any, templates: Iterable[Any]) -> List[Any]:
    demo = is_demo_session(db, session_obj)
    return [t for t in templates if is_demo_student_id(t.student_id) == demo]


def hide_demo_students(students: Iterable[Any]) -> List[Any]:
    return [s for s in students if not is_demo_student_id(s.student_id)]


def hide_demo_classrooms(classrooms: Iterable[Any]) -> List[Any]:
    return [c for c in classrooms if not is_demo_classroom(c)]


def hide_demo_subjects(subjects: Iterable[Any]) -> List[Any]:
    return [s for s in subjects if not is_demo_subject(s)]
