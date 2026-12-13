"""Shared CP-SAT core; no database or workflow dependencies."""

from .engine import SolveResult, solve

__all__ = ["solve", "SolveResult"]
