"""Environment and health-check service shared by REST and MCP."""

from __future__ import annotations

import os
import platform
from typing import Literal

from pydantic import BaseModel

from apple_fm_gateway.backends import FMBackend, SubprocessRunner, discover_apple_cli_path


class MacOSStatus(BaseModel):
    """Host operating system information."""

    system: str
    version: str | None = None


class AppleFMSDKStatus(BaseModel):
    """Availability status of ``apple-fm-sdk``."""

    available: bool
    sdk_installed: bool
    reason: str | None = None


class AppleCLIStatus(BaseModel):
    """Availability status of the ``apple-cli`` native binary."""

    available: bool
    executable: bool
    path: str | None = None


class HealthResponse(BaseModel):
    """Structured response for ``GET /health`` and the ``health_check`` MCP tool."""

    status: Literal["ok", "degraded"]
    macos: MacOSStatus
    apple_fm_sdk: AppleFMSDKStatus
    apple_cli: AppleCLIStatus


class HealthService:
    """Checks macOS version, ``apple-fm-sdk`` availability, and ``apple-cli`` binary."""

    def __init__(
        self,
        fm_backend: FMBackend,
        subprocess_runner: SubprocessRunner,
        *,
        apple_cli_path: str | None = None,
    ) -> None:
        self._fm_backend = fm_backend
        self._subprocess_runner = subprocess_runner
        self._apple_cli_path = apple_cli_path or os.environ.get("APPLE_CLI_PATH")

    async def check(self) -> HealthResponse:
        """Collect environment readiness across OS, ``apple-fm-sdk``, and ``apple-cli``."""
        system = platform.system()
        mac_ver = platform.mac_ver()[0]
        macos_status = MacOSStatus(
            system=system,
            version=mac_ver if mac_ver else None,
        )

        fm_avail = await self._fm_backend.check_availability()
        fm_status = AppleFMSDKStatus(
            available=fm_avail.available,
            sdk_installed=fm_avail.sdk_installed,
            reason=fm_avail.reason,
        )

        cli_path = discover_apple_cli_path(self._apple_cli_path, self._subprocess_runner)
        executable = bool(cli_path and self._subprocess_runner.is_executable(cli_path))
        cli_status = AppleCLIStatus(
            available=executable,
            executable=executable,
            path=cli_path,
        )

        overall: Literal["ok", "degraded"] = (
            "ok" if (fm_status.available and cli_status.available) else "degraded"
        )
        return HealthResponse(
            status=overall,
            macos=macos_status,
            apple_fm_sdk=fm_status,
            apple_cli=cli_status,
        )
