"""Apple Shortcuts execution service wrapping macOS ``shortcuts run``."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from apple_fm_gateway.services.macos_common import (
    MacOSCommandError,
    MacOSPermissionError,
    MacOSServiceBase,
    MacOSValidationError,
)

_SHORTCUTS_TCC_MARKERS: tuple[str, ...] = (
    "not authorized",
    "permission",
    "tcc",
    "automation",
    "apple events",
    "denied",
    "-1743",
    "access not allowed",
)


class ShortcutResult(BaseModel):
    """Structured result for running an Apple Shortcut."""

    name: str
    stdout: str
    stderr: str = ""
    output_path: str | None = None


class ShortcutsService(MacOSServiceBase):
    """Execute macOS Apple Shortcuts via ``shortcuts run``."""

    async def run_shortcut(
        self,
        name: str,
        *,
        input_text: str | None = None,
        input_path: str | Path | None = None,
        output_path: str | Path | None = None,
    ) -> ShortcutResult:
        """Run an Apple Shortcut via ``shortcuts run`` with TCC permission detection."""
        if not name or not name.strip():
            raise MacOSValidationError("Shortcut 'name' must not be empty.")

        args: list[str] = ["shortcuts", "run", name]
        input_data: bytes | None = None
        if input_path is not None:
            args.extend(["-i", str(input_path)])
        elif input_text is not None:
            args.extend(["-i", "-"])
            input_data = input_text.encode("utf-8")

        if output_path is not None:
            args.extend(["-o", str(output_path)])

        res = await self._exec(args, input_data=input_data)
        stdout = res.stdout.decode("utf-8", errors="replace")
        stderr = res.stderr.decode("utf-8", errors="replace").strip()
        if res.returncode != 0:
            combined = f"{stderr}\n{stdout}".lower()
            if any(marker in combined for marker in _SHORTCUTS_TCC_MARKERS):
                raise MacOSPermissionError(
                    f"Automation / Shortcuts permission is required to run '{name}'.",
                    tool="shortcuts",
                    permission_type="Automation / Shortcuts",
                    system_settings_path="System Settings > Privacy & Security > Automation",
                    instructions=[
                        "Open System Settings on macOS.",
                        "Go to Privacy & Security > Automation (and Shortcuts permissions if prompted).",
                        "Allow your terminal, Python runtime, or host application to control Shortcuts and target apps.",
                        "Retry run_shortcut after granting permission.",
                    ],
                    raw_stderr=stderr,
                )
            raise MacOSCommandError(
                f"shortcuts run '{name}' failed: {stderr or 'unknown error'}",
                command="shortcuts",
                returncode=res.returncode,
                stderr=stderr,
            )

        return ShortcutResult(
            name=name,
            stdout=stdout,
            stderr=stderr,
            output_path=str(output_path) if output_path is not None else None,
        )
