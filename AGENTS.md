# Project Overview

Local Apple Foundation Models (`apple-fm-sdk`) gateway exposing an OpenAI-compatible REST API and an MCP server on macOS.

## Tech Stack

- **Core SDK**: `apple-fm-sdk` (Python 3.10+, Apple Silicon, macOS 26.0+)
- **REST API**: [FastAPI](https://fastapi.tiangolo.com/) — OpenAI-compatible endpoints (e.g., `/v1/chat/completions`, `/v1/models`) with SSE streaming support
- **API Docs**: [Scalar](https://scalar.com/) (`scalar-fastapi`) — interactive OpenAPI documentation UI mounted on FastAPI
- **MCP Server**: [FastMCP](https://gofastmcp.com/) (`fastmcp`) — MCP tools and resources mounted or served alongside FastAPI

## Architecture & Conventions

- Share a single `apple-fm-sdk` model/session service layer between FastAPI routes and FastMCP tools.
- Match standard OpenAI API request/response schemas and streaming SSE format so standard OpenAI clients work out of the box.
- Configure FastAPI to serve Scalar as the interactive API documentation UI.
- Keep `README.md` (Traditional Chinese, primary) and `README.en.md` (English) synchronized whenever features, setup steps, or test statuses change.

## Agent skills

### Issue tracker

Issues and specs for this repo are tracked in GitHub Issues (`ek0519/apple-fm-mcp`) via `gh`. See `docs/agents/issue-tracker.md`.

### Triage labels

Uses the five default canonical triage labels (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` and `docs/adr/` at repo root). See `docs/agents/domain.md`.
