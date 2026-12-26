# Project Overview

Local Apple Foundation Models (`apple-fm-sdk`) gateway exposing an OpenAI-compatible REST API and an MCP server on macOS.

## Tech Stack

- **Core SDK**: `apple-fm-sdk` (Python 3.10+, Apple Silicon, macOS 26.0+)
- **REST API**: [FastAPI](https://fastapi.tiangolo.com/) — OpenAI-compatible endpoints (e.g., `/v1/chat/completions`, `/v1/models`) with SSE streaming support
- **API Docs**: [Scalar](https://scalar.com/) (`scalar-fastapi`) — interactive OpenAPI documentation UI mounted on FastAPI
- **MCP Server**: [FastMCP](https://gofastmcp.com/) (`fastmcp`) — MCP tools and resources mounted or served alongside FastAPI

## Architecture & Conventions

- Read `CODING_STANDARDS.md` when implementing features or reviewing changes (shared service layer, single-seam contract tests, temp-file cleanup, MCP path whitelist, bilingual README sync).
- Match standard OpenAI API request/response schemas and streaming SSE format so standard OpenAI clients work out of the box.
- Configure FastAPI to serve Scalar as the interactive API documentation UI.

## Environment Notes

- After installing `apple-fm-sdk` into `.venv`, pass `--no-sync` to `uv run` so `uv` keeps it installed.
- After modifying `swift/apple-cli/`, rebuild the binary with `cd swift/apple-cli && swift build -c release`.
- Local startup example:
  ```bash
  APPLE_FM_ALLOWED_PATHS="$PWD" uv run --no-sync uvicorn apple_fm_gateway.app:app --host 127.0.0.1 --port 8000
  ```

## Agent skills

### Issue tracker

Issues and specs for this repo are tracked in GitHub Issues (`ek0519/apple-fm-mcp`) via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the five default canonical triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` and `docs/adr/` at repo root). See `docs/agents/domain.md`.
