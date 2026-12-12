"""Unified Plugin & Integration Framework for JARVIS.

Provides:
  - BasePlugin: single base interface for every integration plugin with
    connect, disconnect, enable, health_check, retry, rate_limit, configure,
    credential_form, verify_action, and status.
  - RateLimiter: thread-safe token-bucket + server Retry-After cooldown limiter.
  - RetryPolicy: exponential backoff with jitter for transient HTTP/network failures.
  - CredentialField: declarative credential/config schema for per-plugin UI forms.
  - PluginFramework: central registry exposing a live status list and uniform
    lifecycle dispatch across all 13+ integrations.
"""

from __future__ import annotations

import os
import random
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")


# ── Typed Framework Exceptions ────────────────────────────────────────────────

class PluginFrameworkError(RuntimeError):
    """Base error for plugin framework operations."""


class RetryablePluginError(PluginFrameworkError):
    """Transient error eligible for retry with exponential backoff."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retry_after = retry_after


class RateLimitExceededError(PluginFrameworkError):
    """Raised when a plugin's client-side or server-side rate limit blocks a call."""

    def __init__(self, plugin_id: str, wait_seconds: float) -> None:
        super().__init__(
            f"Rate limit reached for '{plugin_id}'. Try again in {wait_seconds:.1f}s."
        )
        self.plugin_id = plugin_id
        self.wait_seconds = wait_seconds


# ── .env Loader (Dependency-Free) ─────────────────────────────────────────────

def load_env_file(base_dir: Path | None = None, *, override: bool = False) -> dict[str, str]:
    """Load key=value pairs from .env into os.environ without external deps."""
    if base_dir is None:
        from memory import config_manager
        base_dir = config_manager.get_base_dir()

    env_path = Path(base_dir) / ".env"
    loaded: dict[str, str] = {}
    if not env_path.is_file():
        return loaded

    try:
        lines = env_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return loaded

    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if not key:
            continue
        if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        loaded[key] = val
        if override or key not in os.environ or not os.environ.get(key):
            os.environ[key] = val
    return loaded


# ── Credential Schema & Policies ──────────────────────────────────────────────

@dataclass(frozen=True)
class CredentialField:
    """Declarative field specification rendered as a credential form per plugin."""

    key: str
    label: str
    field_type: str = "text"  # text | password | textarea | boolean | number | choice | file
    required: bool = False
    secret: bool = False
    placeholder: str = ""
    description: str = ""
    env_var: str = ""
    default: Any = ""
    options: tuple[str, ...] = ()

    def to_dict(self, current_value: Any = None, has_secret: bool = False) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "type": self.field_type,
            "required": self.required,
            "secret": self.secret,
            "placeholder": self.placeholder,
            "description": self.description,
            "env_var": self.env_var,
            "default": self.default,
            "options": list(self.options),
            "value": "" if self.secret else (self.default if current_value is None else current_value),
            "has_value": bool(has_secret if self.secret else (current_value not in (None, ""))),
        }


@dataclass(frozen=True)
class RateLimitConfig:
    """Per-plugin client-side rate-limit policy."""

    requests_per_minute: int = 60
    burst: int = 10
    min_interval_sec: float = 0.0


@dataclass(frozen=True)
class RetryConfig:
    """Per-plugin exponential backoff retry policy."""

    max_attempts: int = 3
    base_delay_sec: float = 0.4
    max_delay_sec: float = 6.0
    backoff_factor: float = 2.0
    jitter_ratio: float = 0.15
    retryable_statuses: tuple[int, ...] = (429, 500, 502, 503, 504)


# ── Rate Limiter & Retry Policy ───────────────────────────────────────────────

class RateLimiter:
    """Thread-safe token-bucket rate limiter with server Retry-After awareness."""

    def __init__(self, plugin_id: str, config: RateLimitConfig | None = None) -> None:
        self.plugin_id = plugin_id
        self.config = config or RateLimitConfig()
        self._lock = threading.Lock()
        self._capacity = float(max(1, self.config.burst))
        self._tokens = float(self._capacity)
        self._refill_per_sec = max(1, self.config.requests_per_minute) / 60.0
        self._last_refill = time.monotonic()
        self._last_call_mono = 0.0
        self._cooldown_until_mono = 0.0
        self.total_requests = 0
        self.throttled_requests = 0

    def _refill_locked(self, now: float) -> None:
        elapsed = max(0.0, now - self._last_refill)
        self._tokens = min(self._capacity, self._tokens + elapsed * self._refill_per_sec)
        self._last_refill = now

    def acquire(self, *, blocking: bool = True, timeout: float = 5.0) -> bool:
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            with self._lock:
                now = time.monotonic()
                self._refill_locked(now)

                cooldown_wait = max(0.0, self._cooldown_until_mono - now)
                interval_wait = 0.0
                if self.config.min_interval_sec > 0 and self._last_call_mono > 0:
                    interval_wait = max(0.0, (self._last_call_mono + self.config.min_interval_sec) - now)
                token_wait = 0.0 if self._tokens >= 1.0 else (1.0 - self._tokens) / self._refill_per_sec

                wait_for = max(cooldown_wait, interval_wait, token_wait)
                if wait_for <= 0.0:
                    self._tokens -= 1.0
                    self._last_call_mono = now
                    self.total_requests += 1
                    return True

                self.throttled_requests += 1
                if not blocking:
                    raise RateLimitExceededError(self.plugin_id, wait_for)
                remaining_budget = deadline - now
                if wait_for > remaining_budget:
                    raise RateLimitExceededError(self.plugin_id, wait_for)

            time.sleep(min(wait_for, 0.25))

    def record_server_rate_limit(self, retry_after_sec: float) -> None:
        delay = max(0.5, min(float(retry_after_sec), 120.0))
        with self._lock:
            self._cooldown_until_mono = max(self._cooldown_until_mono, time.monotonic() + delay)
            self._tokens = 0.0

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            now = time.monotonic()
            self._refill_locked(now)
            cooldown_rem = max(0.0, self._cooldown_until_mono - now)
            return {
                "requests_per_minute": self.config.requests_per_minute,
                "burst": self.config.burst,
                "available_tokens": round(self._tokens, 2),
                "total_requests": self.total_requests,
                "throttled_requests": self.throttled_requests,
                "cooldown_seconds": round(cooldown_rem, 2),
            }


class RetryPolicy:
    """Executes operations with exponential backoff, jitter, and rate limiting."""

    def __init__(self, config: RetryConfig | None = None) -> None:
        self.config = config or RetryConfig()
        self.total_retries = 0
        self.last_attempts = 0

    def execute(
        self,
        fn: Callable[..., T],
        *args: Any,
        rate_limiter: RateLimiter | None = None,
        **kwargs: Any,
    ) -> T:
        attempts = max(1, int(self.config.max_attempts))
        last_exc: BaseException | None = None

        for attempt in range(1, attempts + 1):
            self.last_attempts = attempt
            if rate_limiter is not None:
                rate_limiter.acquire(blocking=True, timeout=8.0)

            try:
                return fn(*args, **kwargs)
            except RetryablePluginError as exc:
                last_exc = exc
                if exc.retry_after is not None and rate_limiter is not None:
                    rate_limiter.record_server_rate_limit(exc.retry_after)
                if attempt >= attempts:
                    raise
                delay = exc.retry_after if exc.retry_after is not None else self._compute_delay(attempt)
            except (TimeoutError, ConnectionError, OSError) as exc:
                last_exc = exc
                if attempt >= attempts:
                    raise
                delay = self._compute_delay(attempt)
            except Exception as exc:
                # Handle requests exceptions cleanly without forcing import at module top
                mod = getattr(type(exc), "__module__", "")
                name = type(exc).__name__
                if mod.startswith("requests") and name in ("Timeout", "ReadTimeout", "ConnectTimeout", "ConnectionError"):
                    last_exc = exc
                    if attempt >= attempts:
                        raise
                    delay = self._compute_delay(attempt)
                else:
                    raise

            self.total_retries += 1
            time.sleep(max(0.01, min(delay, self.config.max_delay_sec)))

        if last_exc is not None:
            raise last_exc
        raise PluginFrameworkError("Retry loop exited unexpectedly.")

    def _compute_delay(self, attempt: int) -> float:
        raw = self.config.base_delay_sec * (self.config.backoff_factor ** (attempt - 1))
        capped = min(raw, self.config.max_delay_sec)
        jitter = capped * self.config.jitter_ratio * random.uniform(-1.0, 1.0)
        return max(0.05, capped + jitter)

    def snapshot(self) -> dict[str, Any]:
        return {
            "max_attempts": self.config.max_attempts,
            "base_delay_sec": self.config.base_delay_sec,
            "max_delay_sec": self.config.max_delay_sec,
            "retryable_statuses": list(self.config.retryable_statuses),
            "total_retries": self.total_retries,
        }


# ── Unified Base Plugin Interface ─────────────────────────────────────────────

class BasePlugin(ABC):
    """Single base interface every JARVIS integration plugin implements.

    Standard lifecycle & reliability methods:
      - connect(**kwargs)
      - disconnect()
      - enable(enabled=True)
      - health_check()
      - retry(fn, *args, **kwargs)
      - rate_limit(blocking=True, timeout=5.0)
      - credential_form()
      - configure(values)
      - verify_action(**kwargs)
      - status()
    """

    id: str = ""
    name: str = ""
    domain: str = ""
    description: str = ""
    category: str = "Integration"
    auth_kind: str = "api_token"
    plugin_tool_name: str = ""
    config_namespace: str = ""
    scopes: tuple[str, ...] = ()
    setup_hint: str = ""
    sample_action_label: str = "Verify Real Action"
    credential_fields: tuple[CredentialField, ...] = ()
    rate_limit_config: RateLimitConfig = field(default_factory=RateLimitConfig)  # type: ignore[assignment]

    def __init__(self) -> None:
        rl_cfg = getattr(self, "rate_limit_config", None)
        if not isinstance(rl_cfg, RateLimitConfig):
            rl_cfg = RateLimitConfig()
        rt_cfg = getattr(self, "retry_config", None)
        if not isinstance(rt_cfg, RetryConfig):
            rt_cfg = RetryConfig()
        self.rate_limiter = RateLimiter(self.id, rl_cfg)
        self.retry_policy = RetryPolicy(rt_cfg)

    def namespace(self) -> str:
        return self.config_namespace or self.id

    def tool_name(self) -> str:
        return self.plugin_tool_name or self.id

    def rate_limit(self, *, blocking: bool = True, timeout: float = 5.0) -> bool:
        """Enforce this plugin's client-side rate limit before an API call."""
        return self.rate_limiter.acquire(blocking=blocking, timeout=timeout)

    def retry(self, fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
        """Run `fn` under this plugin's rate limiter and exponential-backoff retry policy."""
        return self.retry_policy.execute(fn, *args, rate_limiter=self.rate_limiter, **kwargs)

    def http_request(
        self,
        method: str,
        url: str,
        *,
        timeout: float = 15.0,
        **kwargs: Any,
    ):
        """Perform an HTTP request protected by rate_limit() and retry()."""
        import requests

        retryable = set(self.retry_policy.config.retryable_statuses)
        attempts = max(1, self.retry_policy.config.max_attempts)
        state = {"attempt": 0}

        def _do():
            state["attempt"] += 1
            fn = getattr(requests, method.lower(), None)
            if callable(fn):
                resp = fn(url, timeout=timeout, **kwargs)
            else:
                resp = requests.request(method, url, timeout=timeout, **kwargs)
            if resp.status_code in retryable and state["attempt"] < attempts:
                ra_raw = resp.headers.get("Retry-After")
                retry_after: float | None = None
                if ra_raw:
                    try:
                        retry_after = float(ra_raw)
                    except ValueError:
                        retry_after = None
                raise RetryablePluginError(
                    f"HTTP {resp.status_code} from {self.name}",
                    status_code=resp.status_code,
                    retry_after=retry_after,
                )
            return resp

        return self.retry(_do)

    def enable(self, enabled: bool = True) -> dict[str, Any]:
        """Enable or disable the plugin's assistant tool without altering auth credentials."""
        from memory import config_manager

        config_manager.save_plugin_enabled(self.tool_name(), bool(enabled))
        return self.status()

    def is_enabled(self) -> bool:
        from memory import config_manager

        return bool(config_manager.get_plugin_enabled(self.tool_name()))

    @abstractmethod
    def connect(self, **kwargs: Any) -> dict[str, Any]:
        """Establish and verify a live connection."""

    @abstractmethod
    def disconnect(self) -> dict[str, Any]:
        """Revoke/remove stored credentials and mark Disconnected/Not Configured."""

    @abstractmethod
    def health_check(self) -> dict[str, Any]:
        """Verify live API/service reachability and auth validity."""

    @abstractmethod
    def configure(self, values: dict[str, Any]) -> dict[str, Any]:
        """Persist non-secret settings and encrypted credentials for this plugin."""

    @abstractmethod
    def status(self) -> dict[str, Any]:
        """Return non-secret public status dict for the live status list."""

    def credential_form(self) -> list[dict[str, Any]]:
        """Return this plugin's credential form schema populated with non-secret values."""
        from memory import config_manager
        from core import integrations

        cfg = config_manager.get_plugin_config(self.namespace())
        sec = integrations._vault.load_secret(self.id) or {}
        out: list[dict[str, Any]] = []
        for f in self.credential_fields:
            env_val = os.environ.get(f.env_var, "").strip() if f.env_var else ""
            if f.secret:
                has_sec = bool(sec.get(f.key) or env_val)
                out.append(f.to_dict(current_value="", has_secret=has_sec))
            else:
                cur = cfg.get(f.key)
                if cur in (None, "") and env_val:
                    cur = env_val
                out.append(f.to_dict(current_value=cur, has_secret=False))
        return out

    def verify_action(self, **kwargs: Any) -> dict[str, Any]:
        """Execute a real, verifiable sample action for this plugin."""
        st = self.health_check()
        return {
            "ok": bool(st.get("connected")),
            "action": "health_check",
            "summary": st.get("detail") or st.get("error") or st.get("state"),
            "status": st,
        }


# ── Central Registry ──────────────────────────────────────────────────────────

class PluginFrameworkRegistry:
    """Manages all BasePlugin instances and provides the live status list."""

    def __init__(self) -> None:
        self._plugins: dict[str, BasePlugin] = {}
        self._lock = threading.RLock()

    def register(self, plugin: BasePlugin) -> BasePlugin:
        with self._lock:
            self._plugins[plugin.id] = plugin
        return plugin

    def ids(self) -> list[str]:
        with self._lock:
            return list(self._plugins.keys())

    def get(self, plugin_id: str) -> BasePlugin:
        with self._lock:
            if plugin_id not in self._plugins:
                raise ValueError(f"Unknown integration plugin: {plugin_id}")
            return self._plugins[plugin_id]

    def has(self, plugin_id: str) -> bool:
        with self._lock:
            return plugin_id in self._plugins

    def list_plugins(self) -> list[BasePlugin]:
        with self._lock:
            return list(self._plugins.values())

    def live_status_list(self) -> list[dict[str, Any]]:
        """Return live status dictionaries for every registered plugin."""
        return [p.status() for p in self.list_plugins()]

    def credential_form(self, plugin_id: str) -> dict[str, Any]:
        p = self.get(plugin_id)
        return {
            "id": p.id,
            "name": p.name,
            "auth_kind": p.auth_kind,
            "setup_hint": p.setup_hint,
            "fields": p.credential_form(),
        }

    def configure(self, plugin_id: str, values: dict[str, Any]) -> dict[str, Any]:
        return self.get(plugin_id).configure(values)

    def connect(self, plugin_id: str, **kwargs: Any) -> dict[str, Any]:
        return self.get(plugin_id).connect(**kwargs)

    def disconnect(self, plugin_id: str) -> dict[str, Any]:
        return self.get(plugin_id).disconnect()

    def enable(self, plugin_id: str, enabled: bool = True) -> dict[str, Any]:
        return self.get(plugin_id).enable(enabled)

    def health_check(self, plugin_id: str) -> dict[str, Any]:
        return self.get(plugin_id).health_check()

    def verify_action(self, plugin_id: str, **kwargs: Any) -> dict[str, Any]:
        return self.get(plugin_id).verify_action(**kwargs)
