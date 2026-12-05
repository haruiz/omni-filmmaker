"""Shared declarative metadata for application-owned tables."""

from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Base for typed ORM mappings; API contracts remain separate Pydantic schemas."""
