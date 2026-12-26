"""Spotlight search and metadata service wrapping ``mdfind`` and ``mdls``."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from apple_fm_gateway.services.macos_common import (
    MacOSCommandError,
    MacOSServiceBase,
    MacOSValidationError,
)


class SpotlightMatch(BaseModel):
    """A single Spotlight search match with optional metadata."""

    path: str
    metadata: dict[str, Any] | None = None


class SpotlightSearchResult(BaseModel):
    """Structured result for Spotlight search and metadata queries."""

    query: str | None = None
    scope: str | None = None
    total: int
    matches: list[SpotlightMatch] = Field(default_factory=list)


def parse_mdls_output(raw: str) -> dict[str, Any]:
    """Parse ``mdls`` key-value output into a Python dictionary."""
    result: dict[str, Any] = {}
    lines = raw.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if "=" not in line:
            i += 1
            continue
        key_part, val_part = line.split("=", 1)
        key = key_part.strip()
        val = val_part.strip()
        if not key:
            i += 1
            continue

        if val == "(":
            items: list[Any] = []
            i += 1
            while i < len(lines):
                item_line = lines[i].strip()
                if item_line == ")":
                    break
                cleaned = item_line.rstrip(",").strip()
                if cleaned:
                    items.append(_coerce_mdls_scalar(cleaned))
                i += 1
            result[key] = items
        else:
            result[key] = _coerce_mdls_scalar(val)
        i += 1
    return result


def _coerce_mdls_scalar(val: str) -> Any:
    if val == "(null)":
        return None
    if len(val) >= 2 and val.startswith('"') and val.endswith('"'):
        return val[1:-1]
    try:
        return int(val)
    except ValueError:
        pass
    try:
        return float(val)
    except ValueError:
        return val


class SpotlightService(MacOSServiceBase):
    """Search files via Spotlight (``mdfind``) and inspect metadata (``mdls``)."""

    async def spotlight_search(
        self,
        *,
        query: str | None = None,
        path: str | None = None,
        scope: str | None = None,
        limit: int = 50,
        include_metadata: bool = False,
        metadata_keys: Sequence[str] | None = None,
    ) -> SpotlightSearchResult:
        """Search files using ``mdfind`` and/or inspect metadata with ``mdls``."""
        if not query and not path:
            raise MacOSValidationError("Either 'query' or 'path' must be provided.")
        if limit < 1:
            raise MacOSValidationError("'limit' must be at least 1.")

        if path and not query:
            metadata = await self._get_mdls_metadata(path, metadata_keys=metadata_keys)
            return SpotlightSearchResult(
                query=None,
                scope=scope,
                total=1,
                matches=[SpotlightMatch(path=path, metadata=metadata)],
            )

        assert query is not None
        args: list[str] = ["mdfind"]
        if scope:
            args.extend(["-onlyin", scope])
        args.append(query)

        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"mdfind failed: {stderr or 'unknown error'}",
                command="mdfind",
                returncode=res.returncode,
                stderr=stderr,
            )

        raw_lines = res.stdout.decode("utf-8", errors="replace").splitlines()
        paths = [line.strip() for line in raw_lines if line.strip()][:limit]

        matches: list[SpotlightMatch] = []
        for match_path in paths:
            meta = (
                await self._get_mdls_metadata(match_path, metadata_keys=metadata_keys)
                if include_metadata
                else None
            )
            matches.append(SpotlightMatch(path=match_path, metadata=meta))

        return SpotlightSearchResult(
            query=query,
            scope=scope,
            total=len(matches),
            matches=matches,
        )

    async def _get_mdls_metadata(
        self,
        path: str,
        *,
        metadata_keys: Sequence[str] | None = None,
    ) -> dict[str, Any]:
        args: list[str] = ["mdls"]
        if metadata_keys:
            for key in metadata_keys:
                args.extend(["-name", key])
        args.append(path)

        res = await self._exec(args)
        if res.returncode != 0:
            stderr = res.stderr.decode("utf-8", errors="replace").strip()
            raise MacOSCommandError(
                f"mdls failed for '{path}': {stderr or 'unknown error'}",
                command="mdls",
                returncode=res.returncode,
                stderr=stderr,
            )
        return parse_mdls_output(res.stdout.decode("utf-8", errors="replace"))
