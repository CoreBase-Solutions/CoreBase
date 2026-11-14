"""Declarative base for Platform Core models (SQLAlchemy 2.x typed, ADR-0017)."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """All Phase 1 platform tables inherit from this base."""


__all__ = ["Base"]
