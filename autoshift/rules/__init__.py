"""Hard rule checking, independent of SQLite and CP-SAT."""

from .validator import ValidationResult, Violation, validate

__all__ = ["validate", "ValidationResult", "Violation"]
