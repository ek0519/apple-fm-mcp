"""Shared error types, path whitelist checks, and subprocess helpers for macOS CLI services."""

from __future__ import annotations

import os
import shutil
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from apple_fm_gateway.backends import SubprocessResult, SubprocessRunner


class MacOSToolsError(Exception):
    """Base structured error for macOS CLI tool operations."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "macos_tool_error",
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
        }
        if self.details:
            payload.update(self.details)
        return payload


class MacOSValidationError(MacOSToolsError):
    """Raised when tool input parameters or formats are invalid."""

    def __init__(self, message: str, *, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            message,
            code="validation_error",
            status_code=400,
            details=details,
        )


class PathAccessDeniedError(MacOSToolsError):
    """Raised when a local file path is outside the configured whitelist."""

    def __init__(self, path: str, allowed_paths: Sequence[Path]) -> None:
        allowed_str = [str(p) for p in allowed_paths]
        msg = (
            f"Access to path '{path}' is denied: "
            + (
                "no allowed directories are configured."
                if not allowed_str
                else f"path is outside allowed directories {allowed_str}."
            )
        )
        super().__init__(
            msg,
            code="path_access_denied",
            status_code=403,
            details={
                "path": path,
                "allowed_paths": allowed_str,
            },
        )


class MacOSPermissionError(MacOSToolsError):
    """Raised when a macOS TCC / privacy permission is missing."""

    def __init__(
        self,
        message: str,
        *,
        tool: str,
        permission_type: str,
        system_settings_path: str,
        instructions: list[str],
        raw_stderr: str = "",
    ) -> None:
        super().__init__(
            message,
            code="permission_denied",
            status_code=403,
            details={
                "tool": tool,
                "permission_type": permission_type,
                "system_settings_path": system_settings_path,
                "instructions": instructions,
                "raw_stderr": raw_stderr,
            },
        )


class MacOSCommandError(MacOSToolsError):
    """Raised when an underlying macOS CLI command fails or times out."""

    def __init__(
        self,
        message: str,
        *,
        command: str,
        returncode: int | None = None,
        stderr: str = "",
        code: str = "command_failed",
        status_code: int = 500,
    ) -> None:
        super().__init__(
            message,
            code=code,
            status_code=status_code,
            details={
                "command": command,
                "returncode": returncode,
                "stderr": stderr,
            },
        )


def parse_allowed_paths(allowed_paths: Sequence[str | Path] | None) -> tuple[Path, ...]:
    """Resolve explicit allowed paths or fall back to ``APPLE_FM_ALLOWED_PATHS``."""
    if allowed_paths is None:
        env_val = os.environ.get("APPLE_FM_ALLOWED_PATHS", "").strip()
        if not env_val:
            return ()
        raw_items: Sequence[str | Path] = [p for p in env_val.split(os.pathsep) if p.strip()]
    else:
        raw_items = allowed_paths
    return tuple(Path(p).expanduser().resolve() for p in raw_items)


class MacOSServiceBase:
    """Base class providing allowed-path checks and subprocess execution."""

    def __init__(
        self,
        subprocess_runner: SubprocessRunner,
        *,
        allowed_paths: Sequence[str | Path] | None = None,
        default_timeout: float = 30.0,
    ) -> None:
        self._runner = subprocess_runner
        self._allowed_paths: tuple[Path, ...] = parse_allowed_paths(allowed_paths)
        self._default_timeout = default_timeout

    @property
    def allowed_paths(self) -> tuple[Path, ...]:
        """Configured allowed directory prefixes for local file MCP tools."""
        return self._allowed_paths

    def validate_allowed_path(self, path: str | Path) -> Path:
        """Resolve ``path`` and verify it falls inside ``allowed_paths``."""
        resolved = Path(path).expanduser().resolve()
        if not self._allowed_paths:
            raise PathAccessDeniedError(str(path), self._allowed_paths)
        for allowed in self._allowed_paths:
            if resolved == allowed or resolved.is_relative_to(allowed):
                return resolved
        raise PathAccessDeniedError(str(path), self._allowed_paths)

    async def _exec(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
    ) -> SubprocessResult:
        cmd = args[0] if args else ""
        try:
            return await self._runner.run(
                args,
                timeout=timeout or self._default_timeout,
                input_data=input_data,
            )
        except TimeoutError as exc:
            raise MacOSCommandError(
                f"Command '{cmd}' timed out after {timeout or self._default_timeout}s",
                command=cmd,
                code="command_timeout",
                status_code=504,
            ) from exc
        except FileNotFoundError as exc:
            raise MacOSCommandError(
                f"Command '{cmd}' not found on system",
                command=cmd,
                code="command_not_found",
                status_code=500,
            ) from exc

    @staticmethod
    def _cleanup_dir(path: str) -> None:
        shutil.rmtree(path, ignore_errors=True)
