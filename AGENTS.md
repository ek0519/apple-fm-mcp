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
