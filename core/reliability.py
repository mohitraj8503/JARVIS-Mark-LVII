"""core/reliability.py — bounded retries, a breaker and a log of what failed.

WHY THIS EXISTS
    This app already recovers from a bad moment in three separate places, and
    each one grew its own version of the same handful of ideas. `core/gemini.py`
    rests a model for five minutes after a 429 and half a day after a 404.
    `providers/llm_openai.py` lets a dropped request escape as an exception and
    leaves the decision to whoever called it. `core/tasks/engine.py` puts a task
    back in the queue when `NoModel` says the fault was transient.

    What none of them share is the machinery underneath: a bounded number of
    attempts, a wait between them that does not hammer a server that is already
    unwell, a switch that stops asking a service that is plainly down, and a
    record of what went wrong that a person can read afterwards. This file is
    that machinery, once, with nothing imported outside the standard library. It
    knows nothing about Gemini, HTTP, Ollama, Windows or Qt — it takes a
    function, a predicate that says which exceptions deserve another attempt,
    and does the rest.

WHAT IT DELIBERATELY DOES NOT DO
    It does not decide that a failure is retryable. Only the caller knows that a
    503 from a model server is worth a second request while a `KeyError` from
    its own parsing is not, and a library that guesses swallows bugs. Every
    entry point takes `retry_on`.

    It does not hide the failure. When the attempts run out the last exception
    is raised unchanged, with its original traceback, so existing handling keeps
    working — `core/gemini.py` still classifies a rung by the text of the error
    it catches.

    It does not sleep on import, start a thread on import, or read a config
    file. The only global is a failure log with a fixed capacity.
"""
from __future__ import annotations

import functools
import os
import random
import threading
import time
import weakref
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

__all__ = (
    "RetryPolicy",
    "retry",
    "call_with_retry",
    "CircuitBreaker",
    "CircuitOpenError",
    "TimeoutExpired",
    "call_with_timeout",
    "FailureRecord",
    "FailureLog",
    "DEFAULT_LOG",
    "health",
    "enabled",
)

# ─────────────────────────────────────────────────────────────────────────────
#  The switch
# ─────────────────────────────────────────────────────────────────────────────
# Retrying is on by default everywhere it is wired, because the whole point is
# that a transient fault should not reach the person using the assistant. It can
# be turned off without editing code for the case where somebody is debugging a
# provider and wants every request to be the only request:
#
#     JARVIS_RELIABILITY=0        (also: false, no, off)
#
# Anything else — including a typo, or nothing at all — means on. A switch that
# silently disables the safety net because of a misspelt value would be worse
# than not having the switch.
ENV_VAR = "JARVIS_RELIABILITY"
_OFF = frozenset({"0", "false", "no", "off"})


def enabled() -> bool:
    """Whether retries and breakers should do anything right now."""
    return os.environ.get(ENV_VAR, "").strip().lower() not in _OFF


# ─────────────────────────────────────────────────────────────────────────────
#  Retries
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class RetryPolicy:
    """How many tries, and how long to wait between them.

    `attempts` counts the first request, so `attempts=3` is one request and at
    most two retries. `base_delay` is the wait after the first failure and each
    later wait is multiplied by `multiplier`, capped at `max_delay`. `jitter`
    spreads each wait by that fraction either way, so ten clients that failed at
    the same moment do not all come back at the same moment.

    The defaults are deliberately short. Retrying is meant to ride out a server
    restarting or a single dropped packet, not to keep a person waiting: with
    these numbers the whole sequence is under a second of backoff.
    """

    attempts: int = 3
    base_delay: float = 0.25
    multiplier: float = 2.0
    max_delay: float = 2.0
    jitter: float = 0.25

    def __post_init__(self) -> None:
        if self.attempts < 1:
            raise ValueError("attempts must be at least 1")
        if self.base_delay < 0 or self.max_delay < 0:
            raise ValueError("delays cannot be negative")
        if self.multiplier < 1:
            raise ValueError("multiplier must be at least 1")
        if not 0.0 <= self.jitter <= 1.0:
            raise ValueError("jitter must be between 0 and 1")

    def delay_for(self, attempt: int, rand: Callable[[], float] = random.random) -> float:
        """Seconds to wait after the `attempt`-th failure (1-based).

        `rand` is a parameter so a test can pin the jitter instead of asserting
        against a random number.
        """
        if attempt < 1:
            raise ValueError("attempt is 1-based")
        wait = min(self.base_delay * (self.multiplier ** (attempt - 1)), self.max_delay)
        if self.jitter:
            wait *= 1.0 + self.jitter * (2.0 * rand() - 1.0)
        return max(0.0, min(wait, self.max_delay))


def _name_of(fn: Any) -> str:
    return (getattr(fn, "__qualname__", None) or getattr(fn, "__name__", None)
            or type(fn).__name__ or "call")


def _attempt(
    operation: str,
    fn: Callable[..., Any],
    args: tuple,
    kwargs: dict,
    policy: RetryPolicy,
    retry_on: Callable[[Exception], bool],
    log: Optional["FailureLog"],
    sleep: Optional[Callable[[float], None]],
) -> Any:
    """The loop both public entry points share.

    `args`/`kwargs` arrive as containers rather than splatted so the decorator's
    wrapper cannot collide with a wrapped function that has a parameter called
    `policy` or `log` of its own.
    """
    wait = time.sleep if sleep is None else sleep
    failures = 0
    for attempt in range(1, policy.attempts + 1):
        try:
            value = fn(*args, **kwargs)
        except Exception as exc:
            failures += 1
            if log is not None:
                log.record(operation, attempt, exc)
            if not retry_on(exc) or attempt >= policy.attempts:
                raise
            delay = policy.delay_for(attempt)
            if delay > 0:
                wait(delay)
        else:
            if failures and log is not None:
                log.recovered(operation)
            return value
    raise AssertionError("unreachable: the loop either returns or raises")


def call_with_retry(
    operation: str,
    fn: Callable[..., Any],
    *args: Any,
    policy: Optional[RetryPolicy] = None,
    retry_on: Callable[[Exception], bool],
    log: Optional["FailureLog"] = None,
    sleep: Optional[Callable[[float], None]] = None,
    **kwargs: Any,
) -> Any:
    """Call `fn` once, and again while `retry_on` says the failure is passing.

    `operation` is only a label — it is what the failure log shows, so use
    something a person reading a diagnostics screen would recognise
    (`"llm.complete"`, not `"fn"`).

    Raises the last exception unchanged once `policy.attempts` is spent, or the
    first one immediately when `retry_on` returns False.
    """
    return _attempt(
        operation or _name_of(fn), fn, args, kwargs,
        policy or RetryPolicy(),
        retry_on=retry_on,
        log=DEFAULT_LOG if log is None else log,
        sleep=sleep,
    )


def retry(
    retry_on: Callable[[Exception], bool],
    *,
    attempts: int = 3,
    base_delay: float = 0.25,
    multiplier: float = 2.0,
    max_delay: float = 2.0,
    jitter: float = 0.25,
    log: Optional["FailureLog"] = None,
    sleep: Optional[Callable[[float], None]] = None,
    operation: str = "",
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator form of `call_with_retry`.

        @retry(retry_on=is_timeout, attempts=3)
        def fetch(url): ...

    `sleep` is injected for the same reason `CircuitBreaker` takes a clock: a
    test that proves a backoff happened should not spend the backoff. The
    default is `time.sleep`, resolved at call time.
    """

    def decorate(fn: Callable[..., Any]) -> Callable[..., Any]:
        policy = RetryPolicy(attempts=attempts, base_delay=base_delay,
                             multiplier=multiplier, max_delay=max_delay, jitter=jitter)
        label = operation or _name_of(fn)

        @functools.wraps(fn)
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            return _attempt(label, fn, args, kwargs, policy,
                            retry_on=retry_on,
                            log=DEFAULT_LOG if log is None else log,
                            sleep=sleep)

        return wrapper

    return decorate


# ─────────────────────────────────────────────────────────────────────────────
#  The breaker
# ─────────────────────────────────────────────────────────────────────────────
class CircuitOpenError(RuntimeError):
    """The breaker refused the call. Not a transport fault, and never retried."""


class CircuitBreaker:
    """Stops asking a service that is plainly down.

        closed      every call goes through; enough failures in a row opens it
        open        every call is refused at once, without touching the service
        half-open   one probe is allowed after the cooldown; its result closes
                    the breaker or opens it for another cooldown

    A breaker is worth the state it costs when the thing behind it is slow to
    fail — a model server with a 60-second timeout costs a minute per attempt
    while it is down, and the ladder above would pay that on every call.

    `clock` is injected so tests can move time rather than sleep through it. All
    state is behind one lock; `call` releases it before running anything, so a
    slow call never blocks another thread from reading the state.
    """

    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half-open"

    def __init__(
        self,
        name: str,
        *,
        failure_threshold: int = 5,
        cooldown: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
        log: Optional["FailureLog"] = None,
    ) -> None:
        if failure_threshold < 1:
            raise ValueError("failure_threshold must be at least 1")
        if cooldown < 0:
            raise ValueError("cooldown cannot be negative")
        self.name = str(name or "breaker")
        self._threshold = int(failure_threshold)
        self._cooldown = float(cooldown)
        self._clock = clock
        self._log = log
        self._lock = threading.Lock()
        self._state = self.CLOSED
        self._failures = 0
        self._opened_at = 0.0
        self._probing = False
        self._trips = 0
        self._refusals = 0
        with _REGISTRY_LOCK:
            _BREAKERS.add(self)

    # -- state -------------------------------------------------------------
    @property
    def state(self) -> str:
        """What a caller would get if it asked now, cooldown included."""
        now = self._clock()
        with self._lock:
            if self._state == self.OPEN and self._expired(now):
                return self.HALF_OPEN
            return self._state

    def _expired(self, now: float) -> bool:
        return (now - self._opened_at) >= self._cooldown

    def snapshot(self) -> dict:
        """Counters for `health()`. Plain data, safe to serialise.

        The state here is the same answer `state` and `_admit` give, cooldown
        included, so a diagnostics screen does not keep showing "open" for a
        breaker that is already willing to try again.
        """
        now = self._clock()
        with self._lock:
            state = self._state
            if state == self.OPEN and self._expired(now):
                state = self.HALF_OPEN
            return {
                "name": self.name,
                "state": state,
                "failures": self._failures,
                "threshold": self._threshold,
                "cooldown": self._cooldown,
                "trips": self._trips,
                "refusals": self._refusals,
            }

    def reset(self) -> None:
        """Close it by hand — after a settings change, for instance."""
        with self._lock:
            self._state = self.CLOSED
            self._failures = 0
            self._probing = False

    # -- the one public door ----------------------------------------------
    def call(self, fn: Callable[..., Any], *args: Any,
             count: Optional[Callable[[BaseException], bool]] = None,
             **kwargs: Any) -> Any:
        """Run `fn` if the breaker allows it, or raise `CircuitOpenError`.

        `count` decides whether a failure counts toward opening the breaker.
        Pass the retry predicate when the breaker is meant for "the service is
        down": a 400 or a 401 means the service answered, so a half-open probe
        that gets one closes the breaker rather than reopening it. A failure
        that does not count is still raised.

        A probe that never returns leaves the breaker half-open, and later calls
        are refused with "a probe is already running" until it does. The
        caller's own timeout is what bounds that; this module cannot kill it.
        """
        refusal = self._admit()
        if refusal:
            raise CircuitOpenError(refusal)
        try:
            value = fn(*args, **kwargs)
        except BaseException as exc:
            if count is None or count(exc):
                self._failed()
            else:
                self._passed()
            raise
        else:
            self._passed()
            return value

    # -- internals ---------------------------------------------------------
    def _admit(self) -> str:
        """Empty when the call may go ahead, otherwise why it may not.

        The clock is read before the lock so an injected clock cannot deadlock
        by looking at the breaker, and the reason is built under the lock so its
        numbers cannot come from a different moment than the decision.
        """
        now = self._clock()
        with self._lock:
            if self._state == self.OPEN:
                if not self._expired(now):
                    self._refusals += 1
                    left = self._cooldown - (now - self._opened_at)
                    return (f"{self.name} is open after {self._failures} failures in a "
                            f"row; resting for another {max(0.0, left):.1f}s")
                self._state = self.HALF_OPEN
            if self._state == self.HALF_OPEN:
                if self._probing:
                    self._refusals += 1
                    return f"{self.name} is half-open and a probe is already running"
                self._probing = True
            return ""

    def _failed(self) -> None:
        cooldown = self._cooldown
        opened_at = self._clock()
        with self._lock:
            probing = self._state == self.HALF_OPEN
            self._probing = False
            self._failures += 1
            tripped = probing or self._failures >= self._threshold
            if tripped:
                self._state = self.OPEN
                self._opened_at = opened_at
                self._trips += 1
            failures = self._failures
        if tripped and self._log is not None:
            self._log.record(f"breaker:{self.name}", failures,
                             CircuitOpenError(f"opened for {cooldown:g}s"))

    def _passed(self) -> None:
        with self._lock:
            self._probing = False
            self._state = self.CLOSED
            self._failures = 0

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"<CircuitBreaker {self.name} {self.state}>"


# A breaker is worth showing in `health()` without every caller having to
# register it, and it must not keep one alive. Weak, so a provider discarded by
# the settings panel does not leave its breaker in the report for ever.
_BREAKERS: "weakref.WeakSet[CircuitBreaker]" = weakref.WeakSet()
_REGISTRY_LOCK = threading.Lock()


# ─────────────────────────────────────────────────────────────────────────────
#  Waiting for something that has no timeout of its own
# ─────────────────────────────────────────────────────────────────────────────
class TimeoutExpired(TimeoutError):
    """`call_with_timeout` gave up. The work may still be running."""


def call_with_timeout(fn: Callable[..., Any], timeout: float, *args: Any, **kwargs: Any) -> Any:
    """Run `fn` on a daemon thread and wait at most `timeout` seconds for it.

    This is for libraries that block with no way to bound them. On success the
    thread has already finished when the join returns, so nothing is left
    behind. On a timeout the thread is abandoned — Python cannot kill one — and
    it stays alive until the library returns, which is why this is the last
    resort and not a substitute for passing a timeout to the library itself.
    `providers/llm_openai.py` gives httpx its own timeout and does not use this.
    """
    if timeout is None or timeout <= 0:
        raise ValueError("timeout must be positive")

    box: dict = {}

    def _run() -> None:
        try:
            box["value"] = fn(*args, **kwargs)
        except BaseException as exc:  # handed to the waiting thread, not lost
            box["error"] = exc

    worker = threading.Thread(target=_run, name=f"timeout:{_name_of(fn)}", daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise TimeoutExpired(f"{_name_of(fn)} did not finish in {timeout:g}s")
    if "error" in box:
        raise box["error"]
    return box.get("value")


# ─────────────────────────────────────────────────────────────────────────────
#  The log
# ─────────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class FailureRecord:
    """One failed attempt, in the shape a diagnostics screen needs."""

    when: float          # time.time(), so it can be read next to a log line
    operation: str
    attempt: int
    error: str           # the exception's class name
    detail: str = ""

    def as_dict(self) -> dict:
        return {"when": _iso(self.when), "operation": self.operation,
                "attempt": self.attempt, "error": self.error, "detail": self.detail}


def _iso(when: float) -> str:
    try:
        return datetime.fromtimestamp(when, timezone.utc).isoformat(timespec="seconds")
    except (OverflowError, OSError, ValueError):  # pragma: no cover - absurd clock
        return str(when)


class FailureLog:
    """A bounded ring of recent failures, safe to write from any thread.

    Bounded on purpose: this is a voice assistant that may run for weeks, and a
    list that grows with every dropped packet is a memory leak with good
    intentions. Old entries fall out; `total` keeps counting regardless.
    """

    def __init__(self, capacity: int = 200) -> None:
        if capacity < 1:
            raise ValueError("capacity must be at least 1")
        self.capacity = int(capacity)
        self._items: "deque[FailureRecord]" = deque(maxlen=self.capacity)
        self._lock = threading.Lock()
        self._total = 0
        self._recovered = 0

    def record(self, operation: str, attempt: int, error: BaseException,
               when: Optional[float] = None) -> FailureRecord:
        """Add one failed attempt. Returns the record, which is also kept."""
        detail = " ".join(str(error).split())[:200]
        item = FailureRecord(when=time.time() if when is None else when,
                             operation=str(operation), attempt=int(attempt),
                             error=type(error).__name__, detail=detail)
        with self._lock:
            self._items.append(item)
            self._total += 1
        return item

    def recovered(self, operation: str) -> None:
        """Count a call that failed at least once and then succeeded."""
        with self._lock:
            self._recovered += 1

    def recent(self, limit: Optional[int] = None) -> list:
        """Newest first — the order somebody debugging actually wants.

        `limit=0` is an empty list, not everything: a slice of `[-0:]` would
        quietly mean the opposite of what it reads.
        """
        with self._lock:
            items = list(self._items)
        if limit is not None:
            count = int(limit)
            items = items[-count:] if count > 0 else []
        items.reverse()
        return items

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._total = 0
            self._recovered = 0

    @property
    def total(self) -> int:
        """Every attempt ever recorded here, including ones no longer kept."""
        with self._lock:
            return self._total

    def summary(self) -> dict:
        with self._lock:
            items = list(self._items)
            total, recovered = self._total, self._recovered
        by_operation: dict = {}
        by_error: dict = {}
        for item in items:
            by_operation[item.operation] = by_operation.get(item.operation, 0) + 1
            by_error[item.error] = by_error.get(item.error, 0) + 1
        return {
            "capacity": self.capacity,
            "retained": len(items),
            "total": total,
            "recovered": recovered,
            "by_operation": by_operation,
            "by_error": by_error,
            "last": _iso(items[-1].when) if items else None,
        }

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)


# One shared log. Everything that retries writes here unless it was given its
# own, so a diagnostics command reads one place.
DEFAULT_LOG = FailureLog()


def health(log: Optional[FailureLog] = None) -> dict:
    """Counters for a diagnostics screen, or for `python -c`.

    Nothing here writes to it, so a UI can call it on a timer. Cheap: it copies
    at most `capacity` records and reads two dictionaries.
    """
    target = DEFAULT_LOG if log is None else log
    with _REGISTRY_LOCK:
        breakers = sorted((b.snapshot() for b in _BREAKERS), key=lambda s: s["name"])
    return {"enabled": enabled(), "log": target.summary(), "breakers": breakers}
