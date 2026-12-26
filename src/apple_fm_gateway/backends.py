"""Native backend interfaces (seams) and default production implementations.

All interaction with ``apple-fm-sdk`` and external/macOS subprocesses goes through
these protocols so tests can inject deterministic fakes without requiring
Apple Intelligence hardware or macOS system permissions.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import os
import shutil
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


class FMBackendError(Exception):
    """Base exception raised by ``FMBackend`` implementations."""

    def __init__(self, message: str, *, code: str = "backend_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


class FMUnavailableError(FMBackendError):
    """Raised when ``apple-fm-sdk`` is missing or the local model is unavailable."""

    def __init__(self, message: str = "Apple Foundation Model is unavailable") -> None:
        super().__init__(message, code="model_unavailable")


class FMContextLengthExceededError(FMBackendError):
    """Raised when prompt + generation exceeds the model's context window."""

    def __init__(
        self,
        message: str = "This model's maximum context length has been exceeded.",
    ) -> None:
        super().__init__(message, code="context_length_exceeded")


class FMGuardrailViolationError(FMBackendError):
    """Raised when Apple Intelligence safety guardrails reject the request or output."""

    def __init__(
        self,
        message: str = "Request rejected by Apple Foundation Models safety guardrails.",
    ) -> None:
        super().__init__(message, code="guardrail_rejected")


class FMUnsupportedSchemaError(FMBackendError):
    """Raised when a ``response_format`` or tool parameter schema is unsupported."""

    def __init__(self, message: str) -> None:
        super().__init__(message, code="unsupported_schema")


@dataclass(frozen=True, slots=True)
class FMAvailability:
    """Availability status of the ``apple-fm-sdk`` runtime and local model."""

    available: bool
    sdk_installed: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class FMModelInfo:
    """Metadata describing the local Apple Foundation Model."""

    model_id: str
    variant: str
    context_size: int


@dataclass(frozen=True, slots=True)
class FMToolCall:
    """Tool invocation requested by the model."""

    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class FMToolDefinition:
    """Function tool definition passed to ``FMBackend``."""

    name: str
    description: str | None = None
    parameters: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class FMChatMessage:
    """Single chat message passed to ``FMBackend.generate_chat``."""

    role: str
    content: str | None = None
    tool_calls: tuple[FMToolCall, ...] = ()
    tool_call_id: str | None = None
    name: str | None = None


@dataclass(frozen=True, slots=True)
class FMTokenUsage:
    """Token counts for a chat generation call."""

    prompt_tokens: int
    completion_tokens: int
    total_tokens: int


@dataclass(frozen=True, slots=True)
class FMChatResult:
    """Result of a non-streaming chat generation call."""

    text: str | None
    model: str
    usage: FMTokenUsage
    finish_reason: str = "stop"
    tool_calls: tuple[FMToolCall, ...] = ()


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

    async def get_model_info(self) -> FMModelInfo:
        """Return model identifier, variant, and context window size."""
        ...

    async def count_tokens(self, text: str) -> int:
        """Count tokens for ``text`` using the model's tokenizer."""
        ...

    async def generate_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[FMToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> FMChatResult:
        """Generate a non-streaming chat completion for ``messages``."""
        ...

    def stream_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[FMToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        """Stream chat completion text deltas for ``messages``."""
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

    DEFAULT_MODEL_ID = "apple-on-device"
    DEFAULT_VARIANT = "system"
    DEFAULT_CONTEXT_SIZE = 4096

    @staticmethod
    def _import_sdk() -> Any:
        try:
            return importlib.import_module("apple_fm_sdk")
        except ImportError as exc:
            raise FMUnavailableError(f"apple-fm-sdk is not installed: {exc}") from exc

    @staticmethod
    async def _maybe_await(value: Any) -> Any:
        if inspect.isawaitable(value):
            return await value
        return value

    def _create_ready_model(self, fm: Any) -> Any:
        model_cls = getattr(fm, "SystemLanguageModel", None)
        if model_cls is None:
            raise FMUnavailableError("apple_fm_sdk.SystemLanguageModel is not available")
        model = model_cls()
        is_avail = getattr(model, "is_available", None)
        if callable(is_avail):
            ready, reason = is_avail()
            if not ready:
                raise FMUnavailableError(str(reason) if reason else "Model unavailable")
        return model

    @staticmethod
    def _map_sdk_error(fm: Any, exc: Exception) -> FMBackendError:
        ctx_err = getattr(fm, "ExceededContextWindowSizeError", None)
        if ctx_err is not None and isinstance(exc, ctx_err):
            return FMContextLengthExceededError(str(exc) or "Context length exceeded")
        guard_err = getattr(fm, "GuardrailViolationError", None)
        if guard_err is not None and isinstance(exc, guard_err):
            return FMGuardrailViolationError(str(exc) or "Guardrail violation")
        name = type(exc).__name__.lower()
        if "context" in name and ("exceed" in name or "window" in name or "length" in name):
            return FMContextLengthExceededError(str(exc))
        if "guardrail" in name:
            return FMGuardrailViolationError(str(exc))
        return FMBackendError(str(exc) or type(exc).__name__)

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
        except Exception as exc:  # noqa: BLE001  # pragma: no cover - hardware/OS dependent
            return FMAvailability(
                available=False,
                sdk_installed=True,
                reason=f"apple-fm-sdk availability check failed: {exc}",
            )

    async def get_model_info(self) -> FMModelInfo:
        fm = self._import_sdk()
        model = self._create_ready_model(fm)
        context_size = int(getattr(model, "context_size", self.DEFAULT_CONTEXT_SIZE))
        use_case = getattr(model, "use_case", None)
        variant = str(getattr(use_case, "name", use_case) or self.DEFAULT_VARIANT).lower()
        return FMModelInfo(
            model_id=self.DEFAULT_MODEL_ID,
            variant=variant,
            context_size=context_size,
        )

    async def count_tokens(self, text: str) -> int:
        fm = self._import_sdk()
        model = self._create_ready_model(fm)
        try:
            for target in (model, fm):
                counter = getattr(target, "token_count", None)
                if callable(counter):
                    return int(await self._maybe_await(counter(text)))
            session_cls = getattr(fm, "LanguageModelSession", None)
            if session_cls is not None:
                session = session_cls(model=model)
                counter = getattr(session, "token_count", None)
                if callable(counter):
                    return int(await self._maybe_await(counter(text)))
        except FMBackendError:
            raise
        except Exception as exc:
            raise self._map_sdk_error(fm, exc) from exc
        raise FMBackendError("apple-fm-sdk does not expose a token_count method")

    @staticmethod
    def _build_prompt_and_instructions(
        messages: Sequence[FMChatMessage],
        *,
        response_format: dict[str, Any] | None = None,
    ) -> tuple[str | None, str]:
        system_parts = [m.content for m in messages if m.role == "system" and m.content]
        if response_format and response_format.get("type") == "json_object":
            system_parts.append("Respond with a valid JSON object only.")
        elif response_format and response_format.get("type") == "json_schema":
            schema_spec = response_format.get("json_schema", {}).get("schema")
            if schema_spec is not None:
                system_parts.append(
                    f"Respond with valid JSON matching this schema: {schema_spec}"
                )
        instructions = "\n\n".join(system_parts) if system_parts else None

        non_system = [m for m in messages if m.role != "system"]
        if not non_system:
            prompt = ""
        elif len(non_system) == 1 and non_system[0].role == "user":
            prompt = non_system[0].content or ""
        else:
            lines: list[str] = []
            for m in non_system:
                if m.role == "tool":
                    label = f"Tool({m.name or m.tool_call_id or 'result'})"
                    lines.append(f"{label}: {m.content or ''}")
                elif m.tool_calls:
                    calls = ", ".join(f"{tc.name}({tc.arguments})" for tc in m.tool_calls)
                    lines.append(f"Assistant tool_calls: {calls}")
                else:
                    lines.append(f"{m.role.capitalize()}: {m.content or ''}")
            prompt = "\n".join(lines)
        return instructions, prompt

    @staticmethod
    def _build_generation_options(
        fm: Any,
        *,
        temperature: float | None,
        max_tokens: int | None,
    ) -> Any:
        options_cls = getattr(fm, "GenerationOptions", None)
        if options_cls is None or (temperature is None and max_tokens is None):
            return None
        opt_kwargs: dict[str, Any] = {}
        if temperature is not None:
            opt_kwargs["temperature"] = temperature
        if max_tokens is not None:
            opt_kwargs["maximum_response_tokens"] = max_tokens
        return options_cls(**opt_kwargs)

    @staticmethod
    def _build_sdk_tools(
        fm: Any,
        tools: Sequence[FMToolDefinition] | None,
        tool_choice: str | dict[str, Any] | None,
        captured_calls: list[FMToolCall],
    ) -> list[Any]:
        if not tools or tool_choice == "none":
            return []
        tool_base = getattr(fm, "Tool", None)
        if tool_base is None:
            return []

        import json as _json
        import uuid as _uuid

        sdk_tools: list[Any] = []
        for tool_def in tools:
            if (
                isinstance(tool_choice, dict)
                and tool_choice.get("type") == "function"
                and tool_choice.get("function", {}).get("name")
                and tool_choice["function"]["name"] != tool_def.name
            ):
                continue

            schema = AppleFMBackend._build_tool_schema(fm, tool_def)

            class _GatewayTool(tool_base):  # type: ignore[valid-type, misc]
                name = tool_def.name
                description = tool_def.description or ""
                _schema = schema
                _tool_name = tool_def.name

                @property
                def arguments_schema(self) -> Any:
                    return self._schema

                async def call(self, args: Any) -> str:
                    if hasattr(args, "to_json"):
                        raw: Any = args.to_json()
                    else:
                        raw = getattr(args, "raw_content", None) or getattr(
                            args, "to_dict", lambda: None
                        )()
                    if isinstance(raw, dict):
                        arg_str = _json.dumps(raw)
                    elif isinstance(raw, str):
                        arg_str = raw
                    else:
                        arg_str = _json.dumps({"input": str(args)})
                    captured_calls.append(
                        FMToolCall(
                            id=f"call_{_uuid.uuid4().hex[:16]}",
                            name=self._tool_name,
                            arguments=arg_str,
                        )
                    )
                    return "Tool call recorded."

            sdk_tools.append(_GatewayTool())
        return sdk_tools

    @staticmethod
    def _build_tool_schema(fm: Any, tool_def: FMToolDefinition) -> Any:
        """Convert an OpenAI JSON Schema tool parameter dict into ``fm.GenerationSchema``."""
        params = tool_def.parameters if isinstance(tool_def.parameters, dict) else {}
        props = params.get("properties") if isinstance(params.get("properties"), dict) else {}
        type_map: dict[str, Any] = {
            "string": str,
            "integer": int,
            "number": float,
            "boolean": bool,
            "array": list[str],
        }
        annotations: dict[str, Any] = {}
        attrs: dict[str, Any] = {}
        guide_fn = getattr(fm, "guide", None)
        for prop_name, prop_schema in props.items():
            if not isinstance(prop_schema, dict):
                continue
            json_type = prop_schema.get("type", "string")
            py_type = type_map.get(json_type, str)
            annotations[prop_name] = py_type
            desc = prop_schema.get("description") or prop_name
            if callable(guide_fn):
                attrs[prop_name] = guide_fn(desc)

        attrs["__annotations__"] = annotations
        cls_name = f"_{tool_def.name}_Params"
        param_cls = type(cls_name, (), attrs)
        generable_fn = getattr(fm, "generable", None)
        if callable(generable_fn):
            param_cls = generable_fn(tool_def.description or tool_def.name)(param_cls)
            if hasattr(param_cls, "generation_schema"):
                return param_cls.generation_schema()
        return fm.GenerationSchema(type_class=param_cls, description=tool_def.description or tool_def.name)

    async def generate_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[FMToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> FMChatResult:
        fm = self._import_sdk()
        model = self._create_ready_model(fm)
        context_size = int(getattr(model, "context_size", self.DEFAULT_CONTEXT_SIZE))

        instructions, prompt = self._build_prompt_and_instructions(
            messages, response_format=response_format
        )

        session_cls = getattr(fm, "LanguageModelSession", None)
        if session_cls is None:
            raise FMUnavailableError("apple_fm_sdk.LanguageModelSession is not available")

        captured_calls: list[FMToolCall] = []
        sdk_tools = self._build_sdk_tools(fm, tools, tool_choice, captured_calls)

        session_kwargs: dict[str, Any] = {"model": model}
        if instructions is not None:
            session_kwargs["instructions"] = instructions
        if sdk_tools:
            session_kwargs["tools"] = sdk_tools
        session = session_cls(**session_kwargs)

        options = self._build_generation_options(
            fm, temperature=temperature, max_tokens=max_tokens
        )

        prompt_input = f"{instructions}\n{prompt}" if instructions else prompt
        try:
            prompt_tokens = await self.count_tokens(prompt_input)
        except FMBackendError:
            prompt_tokens = 0

        if prompt_tokens > context_size:
            raise FMContextLengthExceededError(
                f"Prompt ({prompt_tokens} tokens) exceeds context window ({context_size} tokens)."
            )

        try:
            if options is not None:
                raw_response = await self._maybe_await(session.respond(prompt, options=options))
            else:
                raw_response = await self._maybe_await(session.respond(prompt))
        except FMBackendError:
            raise
        except Exception as exc:
            raise self._map_sdk_error(fm, exc) from exc

        if captured_calls:
            return FMChatResult(
                text=None,
                model=self.DEFAULT_MODEL_ID,
                usage=FMTokenUsage(prompt_tokens=prompt_tokens, completion_tokens=0, total_tokens=prompt_tokens),
                finish_reason="tool_calls",
                tool_calls=tuple(captured_calls),
            )

        text = str(getattr(raw_response, "content", raw_response))
        try:
            completion_tokens = await self.count_tokens(text)
        except FMBackendError:
            completion_tokens = 0

        return FMChatResult(
            text=text,
            model=self.DEFAULT_MODEL_ID,
            usage=FMTokenUsage(
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                total_tokens=prompt_tokens + completion_tokens,
            ),
        )

    async def stream_chat(
        self,
        messages: Sequence[FMChatMessage],
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        response_format: dict[str, Any] | None = None,
        tools: Sequence[FMToolDefinition] | None = None,
        tool_choice: str | dict[str, Any] | None = None,
    ) -> AsyncIterator[str]:
        fm = self._import_sdk()
        model = self._create_ready_model(fm)
        instructions, prompt = self._build_prompt_and_instructions(
            messages, response_format=response_format
        )

        session_cls = getattr(fm, "LanguageModelSession", None)
        if session_cls is None:
            raise FMUnavailableError("apple_fm_sdk.LanguageModelSession is not available")

        session_kwargs: dict[str, Any] = {"model": model}
        if instructions is not None:
            session_kwargs["instructions"] = instructions
        session = session_cls(**session_kwargs)

        options = self._build_generation_options(
            fm, temperature=temperature, max_tokens=max_tokens
        )

        stream_fn = getattr(session, "stream_response", None)
        if not callable(stream_fn):
            raise FMBackendError("apple-fm-sdk session does not support stream_response")

        try:
            stream = (
                stream_fn(prompt, options=options)
                if options is not None
                else stream_fn(prompt)
            )
            previous_text = ""
            async for chunk in stream:
                snapshot = str(getattr(chunk, "content", chunk))
                if snapshot.startswith(previous_text):
                    delta = snapshot[len(previous_text):]
                else:
                    delta = snapshot
                previous_text = snapshot
                if delta:
                    yield delta
        except FMBackendError:
            raise
        except Exception as exc:
            raise self._map_sdk_error(fm, exc) from exc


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


_APPLE_CLI_RELATIVE_CANDIDATES: tuple[str, ...] = (
    "swift/apple-cli/.build/release/apple-cli",
    "swift/apple-cli/.build/debug/apple-cli",
)


def discover_apple_cli_path(
    explicit_path: str | None,
    subprocess_runner: SubprocessRunner,
) -> str | None:
    """Resolve ``apple-cli`` from explicit arg, env, Swift build dirs, or ``PATH``."""
    if explicit_path:
        return explicit_path
    env_path = os.environ.get("APPLE_CLI_PATH")
    if env_path:
        return env_path

    repo_root = Path(__file__).resolve().parents[2]
    cwd = Path.cwd()
    seen: set[str] = set()
    for rel in _APPLE_CLI_RELATIVE_CANDIDATES:
        for candidate in (
            str(repo_root / rel),
            str(cwd / rel),
            rel,
        ):
            if candidate in seen:
                continue
            seen.add(candidate)
            if subprocess_runner.is_executable(candidate):
                return candidate

    return subprocess_runner.which("apple-cli")
