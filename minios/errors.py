"""Shared errors with stable shell-facing error codes."""

from __future__ import annotations


class MiniOSError(Exception):
    """An expected MiniOS error that is safe to show in the shell."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message

    def __str__(self) -> str:
        return f"ERR {self.code}: {self.message}"
