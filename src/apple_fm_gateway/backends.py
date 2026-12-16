"""Native backend interfaces (seams) and default production implementations.

All interaction with ``apple-fm-sdk`` and external/macOS subprocesses goes through
these protocols so tests can inject deterministic fakes without requiring
Apple Intelligence hardware or macOS system permissions.
"""

from __future__ import annotations

import asyncio
import importlib
import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol, runtime_checkable


@dataclass(frozen=True, slots=True)
class FMAvailability:
    """Availability status of the ``apple-fm-sdk`` runtime and local model."""

    available: bool
    sdk_installed: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class SubprocessResult:
    """Result of an executed subprocess."""

    returncode: int
    stdout: bytes
    stderr: bytes


@runtime_checkable
class FMBackend(Protocol):
    """Abstraction over ``apple-fm-sdk``."""

    async def check_availability(self) -> FMAvailability:
        """Check whether ``apple-fm-sdk`` is installed and the local model is ready."""
        ...


@runtime_checkable
class SubprocessRunner(Protocol):
    """Abstraction over ``apple-cli`` and macOS built-in CLI execution."""

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        """Execute a command asynchronously and return its exit code and output."""
        ...

    def which(self, binary: str) -> str | None:
        """Locate an executable on ``PATH`` or return ``None``."""
        ...

    def is_executable(self, path: str) -> bool:
        """Return ``True`` if ``path`` exists as a regular executable file."""
        ...


class AppleFMBackend:
    """Production ``FMBackend`` that lazily imports ``apple_fm_sdk``."""

    async def check_availability(self) -> FMAvailability:
        try:
            fm = importlib.import_module("apple_fm_sdk")
        except ImportError as exc:
            return FMAvailability(
                available=False,
                sdk_installed=False,
                reason=f"apple-fm-sdk is not installed: {exc}",
            )

        try:
            model_cls = getattr(fm, "SystemLanguageModel", None)
            if model_cls is None:
                return FMAvailability(
                    available=True,
                    sdk_installed=True,
                    reason=None,
                )

            model = model_cls()
            is_avail = getattr(model, "is_available", None)
            if callable(is_avail):
                ready, reason = is_avail()
                return FMAvailability(
                    available=bool(ready),
                    sdk_installed=True,
                    reason=None if ready else (str(reason) if reason else "Model unavailable"),
                )
            return FMAvailability(available=True, sdk_installed=True, reason=None)
        except Exception as exc:  # pragma: no cover - hardware/OS dependent
            return FMAvailability(
                available=False,
                sdk_installed=True,
                reason=f"apple-fm-sdk availability check failed: {exc}",
            )


class AsyncSubprocessRunner:
    """Production ``SubprocessRunner`` backed by ``asyncio.create_subprocess_exec``."""

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        if not args:
            raise ValueError("args must not be empty")

        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE if input_data is not None else None,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=cwd,
        )
        try:
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(input=input_data),
                timeout=timeout,
            )
        except TimeoutError:
            proc.kill()
            await proc.wait()
            raise

        return SubprocessResult(
            returncode=proc.returncode if proc.returncode is not None else -1,
            stdout=stdout or b"",
            stderr=stderr or b"",
        )

    def which(self, binary: str) -> str | None:
        return shutil.which(binary)

    def is_executable(self, path: str) -> bool:
        return os.path.isfile(path) and os.access(path, os.X_OK)
