from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

_ALLOWED_ENV_KEYS = {
    "LLM_PROVIDER",
    "LLM_TIMEOUT_SECONDS",
    "LLM_MAX_CALLS_PER_PROCESS",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "ANTHROPIC_MODEL",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL",
    "ANTHROPIC_DEFAULT_SONNET_MODEL",
    "ANTHROPIC_DEFAULT_OPUS_MODEL",
    "MINIMAX_API_KEY",
}


def _load_local_env() -> dict[str, str]:
    """Read allowlisted settings from the project-local .env file.

    Process environment variables take precedence. Values are returned to the
    caller instead of being copied into os.environ, and secrets are never
    logged or persisted by this module.
    """

    configured_path = os.getenv("LLM_ENV_FILE")
    env_path = (
        Path(configured_path).expanduser()
        if configured_path
        else Path(__file__).resolve().parents[2] / ".env"
    )
    values: dict[str, str] = {}
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except (FileNotFoundError, NotADirectoryError):
        return values

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line.removeprefix("export ").strip()
        key, separator, value = line.partition("=")
        key = key.strip()
        if not separator or key not in _ALLOWED_ENV_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        values[key] = value
    return values


def _merged_env() -> dict[str, str]:
    values = _load_local_env()
    for key in _ALLOWED_ENV_KEYS:
        if key in os.environ:
            values[key] = os.environ[key]
    return values


def _is_placeholder_token(token: str) -> bool:
    normalized = token.strip().lower()
    return (
        not normalized
        or "xxxx" in normalized
        or normalized.startswith("<")
        or normalized in {"your-api-key", "your-token", "changeme", "replace-me"}
    )


@dataclass(frozen=True)
class LlmResult:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0


class MiniMaxAnthropicClient:
    """MiniMax Token Plan client using the Anthropic Messages protocol.

    The subscription token is read only from the process environment or the
    project-local .env file. It is never logged or persisted by this client.
    A per-process call cap protects the subscription quota from accidental
    evaluation loops; callers fall back to their offline implementation when
    the cap is reached.
    """

    provider = "minimax-token-plan"

    def __init__(
        self,
        auth_token: str,
        base_url: str = "https://api.minimax.cn/anthropic",
        model: str = "MiniMax-M3.1-Flash",
        timeout_seconds: float = 60.0,
        max_calls_per_process: int | None = 200,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        if _is_placeholder_token(auth_token):
            raise ValueError("MiniMax auth token is missing or still a placeholder")
        if timeout_seconds <= 0:
            raise ValueError("LLM timeout must be positive")
        if max_calls_per_process is not None and max_calls_per_process <= 0:
            raise ValueError("LLM max calls per process must be positive")
        self._auth_token = auth_token.strip()
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.max_calls_per_process = max_calls_per_process
        self._opener = opener or urllib.request.urlopen
        self._call_count = 0
        self._call_lock = threading.Lock()

    @property
    def call_count(self) -> int:
        with self._call_lock:
            return self._call_count

    @classmethod
    def from_env(
        cls, env: Mapping[str, str] | None = None
    ) -> "MiniMaxAnthropicClient | None":
        values = dict(env) if env is not None else _merged_env()
        provider = values.get("LLM_PROVIDER", "offline").strip().lower()
        if provider not in {"minimax", "minimax-token-plan"}:
            return None
        token = values.get("ANTHROPIC_AUTH_TOKEN") or values.get("MINIMAX_API_KEY") or ""
        if _is_placeholder_token(token):
            raise ValueError(
                "LLM_PROVIDER=minimax requires a real ANTHROPIC_AUTH_TOKEN "
                "or MINIMAX_API_KEY in the local .env file"
            )
        model = (
            values.get("ANTHROPIC_MODEL")
            or values.get("ANTHROPIC_DEFAULT_SONNET_MODEL")
            or values.get("ANTHROPIC_DEFAULT_OPUS_MODEL")
            or values.get("ANTHROPIC_DEFAULT_HAIKU_MODEL")
            or "MiniMax-M3.1-Flash"
        )
        max_calls_raw = values.get("LLM_MAX_CALLS_PER_PROCESS", "200").strip()
        max_calls = None if max_calls_raw.lower() in {"", "none", "unlimited"} else int(max_calls_raw)
        return cls(
            auth_token=token,
            base_url=values.get("ANTHROPIC_BASE_URL", "https://api.minimax.cn/anthropic"),
            model=model,
            timeout_seconds=float(values.get("LLM_TIMEOUT_SECONDS", "60")),
            max_calls_per_process=max_calls,
        )

    def _reserve_call(self) -> None:
        with self._call_lock:
            if (
                self.max_calls_per_process is not None
                and self._call_count >= self.max_calls_per_process
            ):
                raise RuntimeError(
                    "MiniMax per-process call budget exceeded; using offline fallback"
                )
            self._call_count += 1

    def complete(
        self,
        *,
        system: str,
        user: str,
        max_tokens: int = 800,
        effort: str = "low",
    ) -> LlmResult:
        if max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        self._reserve_call()
        payload = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "output_config": {"effort": effort},
        }
        request = urllib.request.Request(
            f"{self.base_url}/v1/messages",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self._auth_token}",
                "Content-Type": "application/json",
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        try:
            with self._opener(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            # Do not include response bodies: providers may echo request data.
            raise RuntimeError(f"MiniMax request failed with HTTP {exc.code}") from exc
        except (urllib.error.URLError, TimeoutError) as exc:
            raise RuntimeError("MiniMax request failed due to a network error") from exc

        text = "".join(
            block.get("text", "")
            for block in data.get("content", [])
            if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        if not text:
            raise RuntimeError("MiniMax response did not contain text")
        usage = data.get("usage") or {}
        return LlmResult(
            text=text,
            provider=self.provider,
            model=str(data.get("model") or self.model),
            input_tokens=int(usage.get("input_tokens") or 0),
            output_tokens=int(usage.get("output_tokens") or 0),
            cache_read_input_tokens=int(usage.get("cache_read_input_tokens") or 0),
        )
