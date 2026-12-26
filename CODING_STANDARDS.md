# Coding Standards

Judgement-call review rules for changes in this repository. Apply every rule when implementing features or reviewing diffs.

## Shared Service Layer

Keep business logic in the shared service layer (`src/apple_fm_gateway/services/`) and treat FastAPI routers and FastMCP tools as thin adapters over it. Share validation, parsing, and response shaping in service helpers so REST and MCP stay consistent.

## Single-Seam Contract Testing

Write default tests (`uv run --no-sync pytest -m "not macos"`) against the existing injected seams: `FMBackend` for Apple Foundation Models and `SubprocessRunner` for `apple-cli` / macOS commands. Keep these tests deterministic and hardware-independent. Place real SDK or compiled `apple-cli` checks in `tests/test_macos_e2e.py` under `@pytest.mark.macos`.

## Temp-File Cleanup

Clean up temporary files created for uploads or intermediate CLI input/output on both success and failure paths (using context managers or `try`/`finally` blocks).

## Local Path Whitelist

Enforce `validate_allowed_path` on every MCP tool that reads or writes local filesystem paths. Validate before invoking subprocesses or opening files.

## Bilingual Documentation Sync

Update `README.md` (Traditional Chinese, primary) and `README.en.md` (English) together whenever user-facing endpoints, MCP tools, setup steps, environment variables, or test statuses change.
