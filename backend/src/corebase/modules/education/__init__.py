"""Education module — Courses/Cohorts/Attendance + Study Abroad & University Commissions."""

from __future__ import annotations

EDUCATION_PERMISSIONS: tuple[str, ...] = (
    "education.student.read",
    "education.student.write",
    "education.course.read",
    "education.course.write",
    "education.abroad.read",
    "education.abroad.write",
)
