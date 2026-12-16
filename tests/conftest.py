"""Shared test fakes and fixtures for Apple FM Local Gateway."""

from __future__ import annotations

from collections.abc import Sequence

from apple_fm_gateway.backends import FMAvailability, SubprocessResult


class FakeFMBackend:
    """In-memory fake ``FMBackend`` for deterministic tests."""

    def __init__(
        self,
        *,
        available: bool = True,
        sdk_installed: bool = True,
        reason: str | None = None,
    ) -> None:
        self.available = available
        self.sdk_installed = sdk_installed
        self.reason = reason

    async def check_availability(self) -> FMAvailability:
        return FMAvailability(
            available=self.available,
            sdk_installed=self.sdk_installed,
            reason=self.reason,
        )


class FakeSubprocessRunner:
    """In-memory fake ``SubprocessRunner`` for deterministic tests."""

    def __init__(
        self,
        *,
        which_map: dict[str, str] | None = None,
        executables: dict[str, bool] | None = None,
    ) -> None:
        self.which_map: dict[str, str] = which_map or {}
        self.executables: dict[str, bool] = executables or {}
        self.calls: list[list[str]] = []

    async def run(
        self,
        args: Sequence[str],
        *,
        timeout: float | None = None,
        input_data: bytes | None = None,
        cwd: str | None = None,
    ) -> SubprocessResult:
        self.calls.append(list(args))
        return SubprocessResult(returncode=0, stdout=b"", stderr=b"")

    def which(self, binary: str) -> str | None:
        return self.which_map.get(binary)

    def is_executable(self, path: str) -> bool:
        return self.executables.get(path, False)
