"""Tests for core/reliability.py — and the one place it is wired into.

Pure Python on purpose: no PyQt, no win32, no network, and no retry wait is
real. Every backoff is recorded through the injected `sleep`, every clock is a
list the test moves, and the provider tests swap the httpx module for a stub
that answers from a list. The only real sleep is the 0.3 seconds the timeout
test spends proving a timeout.

    python -m pytest tests/test_reliability_layer.py -q
"""
from __future__ import annotations

import json
import threading
import time

import pytest

from core import reliability as rel


class Transient(Exception):
    """Stands in for a timeout or a 503 — the call may work next time."""


class Fatal(Exception):
    """Stands in for a 400 or a bug — the call will never work."""


def _transient(exc: BaseException) -> bool:
    return isinstance(exc, Transient)


def _boom(message: str = "down"):
    def fail():
        raise Transient(message)
    return fail


def _wait_for_stray_threads(timeout: float = 2.0) -> None:
    """Abandoned `call_with_timeout` threads finish on their own; let them."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not any(t.name.startswith("timeout:") and t.is_alive()
                   for t in threading.enumerate()):
            return
        time.sleep(0.01)


# ─────────────────────────────────────────────────────────────────────────────
#  Retry
# ─────────────────────────────────────────────────────────────────────────────
def test_a_call_that_works_is_made_once_and_never_waited_on():
    calls, waits = [], []

    got = rel.call_with_retry(
        "job", lambda: calls.append(1) or "ok",
        retry_on=_transient, log=rel.FailureLog(), sleep=waits.append)

    assert got == "ok"
    assert calls == [1]
    assert waits == []


def test_retry_succeeds_after_transient_failures():
    log, waits = rel.FailureLog(), []
    answers = [Transient("503 loading"), Transient("timed out"), "answer"]

    def work():
        item = answers.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    got = rel.call_with_retry("llm.complete", work, retry_on=_transient,
                              log=log, sleep=waits.append)

    assert got == "answer"
    assert len(waits) == 2
    assert waits[1] > waits[0]          # exponential, before any jitter
    assert log.summary()["recovered"] == 1
    # Both failed attempts are on record, newest first, with their attempt number.
    assert [r.attempt for r in log.recent()] == [2, 1]
    assert {r.error for r in log.recent()} == {"Transient"}


def test_retry_stops_at_max_attempts_and_raises_the_last_error():
    log, calls = rel.FailureLog(), []

    def work():
        calls.append(1)
        raise Transient(f"boom {len(calls)}")

    with pytest.raises(Transient) as caught:
        rel.call_with_retry("job", work,
                            policy=rel.RetryPolicy(attempts=3, base_delay=0.0),
                            retry_on=_transient, log=log, sleep=lambda _s: None)

    assert len(calls) == 3
    assert str(caught.value) == "boom 3"
    assert log.total == 3
    assert log.summary()["recovered"] == 0


def test_a_non_retryable_error_propagates_on_the_first_attempt():
    calls = []
    log = rel.FailureLog()

    def work():
        calls.append(1)
        raise Fatal("400 no such model")

    with pytest.raises(Fatal):
        rel.call_with_retry("job", work, retry_on=_transient, log=log,
                            sleep=lambda _s: None)

    assert calls == [1]
    # A failure that was never retried is still worth showing in the log.
    assert log.total == 1
    assert log.recent(1)[0].attempt == 1


def test_a_programming_error_is_not_retried_even_with_attempts_to_spare():
    calls = []

    def work():
        calls.append(1)
        return {}["missing"]

    with pytest.raises(KeyError):
        rel.call_with_retry("job", work, retry_on=_transient,
                            log=rel.FailureLog(), sleep=lambda _s: None)

    assert calls == [1]


def test_backoff_grows_then_stops_at_the_cap():
    policy = rel.RetryPolicy(attempts=6, base_delay=0.25, multiplier=2.0,
                             max_delay=2.0, jitter=0.0)
    assert [policy.delay_for(n) for n in range(1, 6)] == [0.25, 0.5, 1.0, 2.0, 2.0]


def test_jitter_only_nudges_a_delay_inside_its_bounds():
    policy = rel.RetryPolicy(base_delay=1.0, max_delay=10.0, jitter=0.25)
    assert policy.delay_for(1, rand=lambda: 0.0) == pytest.approx(0.75)
    assert policy.delay_for(1, rand=lambda: 0.5) == pytest.approx(1.0)
    assert policy.delay_for(1, rand=lambda: 1.0) == pytest.approx(1.25)


def test_a_policy_refuses_numbers_that_cannot_work():
    with pytest.raises(ValueError):
        rel.RetryPolicy(attempts=0)
    with pytest.raises(ValueError):
        rel.RetryPolicy(jitter=1.5)
    with pytest.raises(ValueError):
        rel.RetryPolicy(multiplier=0.5)


def test_the_decorator_keeps_the_function_it_wrapped():
    calls = []

    @rel.retry(retry_on=_transient, attempts=2, base_delay=0.0, log=rel.FailureLog())
    def named(a, b=2):
        """Docstring kept."""
        calls.append((a, b))
        return a + b

    assert named(1, b=5) == 6
    assert named.__name__ == "named"
    assert named.__doc__ == "Docstring kept."
    assert calls == [(1, 5)]


def test_the_decorator_retries_like_the_direct_call():
    attempts = []

    @rel.retry(retry_on=_transient, attempts=3, base_delay=0.0)
    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise Transient("again")
        return "made it"

    assert flaky() == "made it"
    assert len(attempts) == 3


# ─────────────────────────────────────────────────────────────────────────────
#  Circuit breaker
# ─────────────────────────────────────────────────────────────────────────────
def _open_breaker(now, threshold=2, cooldown=10.0, name="test"):
    breaker = rel.CircuitBreaker(name, failure_threshold=threshold,
                                 cooldown=cooldown, clock=lambda: now[0])
    for _ in range(threshold):
        with pytest.raises(Transient):
            breaker.call(_boom())
    return breaker


def test_a_closed_breaker_lets_everything_through():
    breaker = rel.CircuitBreaker("fine", failure_threshold=2, clock=lambda: 0.0)
    assert breaker.call(lambda: 7) == 7
    assert breaker.state == "closed"
    assert breaker.snapshot()["failures"] == 0


def test_the_breaker_opens_at_the_threshold_and_stops_calling():
    now = [0.0]
    breaker = _open_breaker(now, threshold=2)

    assert breaker.state == "open"
    calls = []
    with pytest.raises(rel.CircuitOpenError):
        breaker.call(lambda: calls.append(1))

    assert calls == []                   # never reached the thing behind it
    assert breaker.snapshot()["refusals"] == 1
    assert breaker.snapshot()["trips"] == 1


def test_the_breaker_half_opens_after_the_cooldown_and_closes_on_a_good_probe():
    now = [0.0]
    breaker = _open_breaker(now, threshold=2, cooldown=10.0)

    assert breaker.state == "open"
    now[0] = 10.0
    assert breaker.state == "half-open"
    assert breaker.call(lambda: "back") == "back"
    assert breaker.state == "closed"
    assert breaker.snapshot()["failures"] == 0


def test_a_failed_probe_opens_it_again_for_another_cooldown():
    now = [0.0]
    breaker = _open_breaker(now, threshold=2, cooldown=10.0)

    now[0] = 10.0
    with pytest.raises(Transient):
        breaker.call(_boom())

    assert breaker.state == "open"
    now[0] = 19.0
    assert breaker.state == "open"       # the cooldown restarted at the failure
    now[0] = 20.0
    assert breaker.state == "half-open"


def test_only_one_probe_runs_while_half_open():
    now = [0.0]
    breaker = _open_breaker(now, threshold=1, cooldown=5.0)
    now[0] = 5.0

    started, release = threading.Event(), threading.Event()

    def slow_probe():
        started.set()
        release.wait(2.0)
        return "probe"

    worker = threading.Thread(target=lambda: breaker.call(slow_probe), daemon=True)
    worker.start()
    try:
        assert started.wait(2.0)
        with pytest.raises(rel.CircuitOpenError):
            breaker.call(lambda: "second")
    finally:
        release.set()
        worker.join(2.0)

    assert not worker.is_alive()
    assert breaker.state == "closed"


def test_reset_closes_it_by_hand():
    now = [0.0]
    breaker = _open_breaker(now, threshold=1)
    assert breaker.state == "open"
    breaker.reset()
    assert breaker.state == "closed"
    assert breaker.call(lambda: True) is True


def test_a_failure_that_does_not_count_closes_a_half_open_breaker():
    # "The server answered and said no" is not an outage. A 400 during the probe
    # must close the breaker, not reopen it.
    now = [0.0]
    breaker = _open_breaker(now, threshold=1, cooldown=5.0)
    now[0] = 5.0

    def refused():
        raise Fatal("400 no such model")

    with pytest.raises(Fatal):
        breaker.call(refused, count=lambda exc: isinstance(exc, Transient))

    assert breaker.state == "closed"
    assert breaker.snapshot()["failures"] == 0


def test_a_counted_failure_still_opens_it():
    breaker = rel.CircuitBreaker("counted", failure_threshold=2, clock=lambda: 0.0)

    for _ in range(2):
        with pytest.raises(Transient):
            breaker.call(_boom(), count=lambda exc: isinstance(exc, Transient))

    assert breaker.state == "open"


# ─────────────────────────────────────────────────────────────────────────────
#  Timeouts
# ─────────────────────────────────────────────────────────────────────────────
def test_call_with_timeout_returns_what_the_call_returned():
    assert rel.call_with_timeout(lambda: 42, 1.0) == 42


def test_call_with_timeout_gives_up_on_a_call_that_hangs():
    with pytest.raises(rel.TimeoutExpired):
        rel.call_with_timeout(lambda: time.sleep(0.3), 0.01)
    _wait_for_stray_threads()


def test_call_with_timeout_raises_the_real_error_not_a_timeout():
    def fail():
        raise Fatal("the work said no")

    with pytest.raises(Fatal):
        rel.call_with_timeout(fail, 1.0)


def test_a_call_that_finished_leaves_no_thread_behind():
    _wait_for_stray_threads()
    baseline = threading.active_count()
    for _ in range(5):
        assert rel.call_with_timeout(lambda: None, 2.0) is None
    assert threading.active_count() == baseline
    assert not any(t.name.startswith("timeout:") for t in threading.enumerate())


def test_call_with_timeout_needs_a_positive_timeout():
    with pytest.raises(ValueError):
        rel.call_with_timeout(lambda: None, 0)


# ─────────────────────────────────────────────────────────────────────────────
#  Failure log and health
# ─────────────────────────────────────────────────────────────────────────────
def test_the_log_stops_at_its_capacity():
    log = rel.FailureLog(capacity=5)
    for n in range(1, 51):
        log.record("job", 1, Fatal(f"failure {n}"))

    assert len(log) == 5
    assert log.total == 50               # the counter is not capped
    kept = [item.detail for item in log.recent()]
    assert kept[0] == "failure 50"       # newest first
    assert kept[-1] == "failure 46"


def test_the_log_keeps_the_fields_a_diagnostics_screen_needs():
    log = rel.FailureLog()
    log.record("llm.complete:qwen3", 2, Transient("503 loading model"))

    item = log.recent(1)[0]
    assert item.operation == "llm.complete:qwen3"
    assert item.attempt == 2
    assert item.error == "Transient"
    assert item.detail == "503 loading model"
    assert item.when <= time.time()
    assert "T" in item.as_dict()["when"]


def test_the_log_survives_twenty_threads_writing_at_once():
    log = rel.FailureLog(capacity=100)

    def worker(n):
        for i in range(50):
            log.record(f"job-{n}", i, Fatal("concurrent"))

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5.0)

    assert log.total == 1000
    assert len(log) == 100
    assert all(not thread.is_alive() for thread in threads)


def test_the_breaker_survives_twenty_threads_at_once():
    breaker = rel.CircuitBreaker("busy", failure_threshold=3, cooldown=600.0)
    reached, refused = [], []

    def failing():
        reached.append(1)
        raise Transient("down")

    def worker():
        for _ in range(20):
            try:
                breaker.call(failing)
            except Transient:
                pass
            except rel.CircuitOpenError:
                refused.append(1)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(5.0)

    # Every one of the 400 calls either reached the failing thing or was
    # refused; none was lost, and the breaker ended up open rather than crashed.
    assert len(reached) + len(refused) == 400
    assert breaker.state == "open"


def test_health_reports_the_log_and_the_breakers():
    log = rel.FailureLog(capacity=4)
    log.record("job", 1, Fatal("x"))
    breaker = rel.CircuitBreaker("health-example", failure_threshold=1, log=log)
    with pytest.raises(Transient):
        breaker.call(_boom())

    report = rel.health(log)

    assert report["log"]["total"] == 2       # the call, plus the breaker tripping
    assert report["log"]["by_operation"]["job"] == 1
    assert report["log"]["by_error"]["Fatal"] == 1
    assert report["log"]["capacity"] == 4
    assert any(item["name"] == "health-example" and item["state"] == "open"
               for item in report["breakers"])


def test_clear_empties_it():
    log = rel.FailureLog()
    log.record("job", 1, Fatal("x"))
    log.clear()
    assert len(log) == 0 and log.total == 0
    assert log.recent() == []


def test_recent_zero_returns_nothing_not_everything():
    log = rel.FailureLog()
    log.record("job", 1, Fatal("x"))
    assert log.recent(0) == []
    assert len(log.recent()) == 1


def test_snapshot_follows_the_cooldown():
    now = [0.0]
    breaker = _open_breaker(now, threshold=1, cooldown=30.0)
    assert breaker.snapshot()["state"] == "open"

    now[0] = 30.0
    assert breaker.snapshot()["state"] == "half-open"


def test_the_switch_reads_the_environment(monkeypatch):
    monkeypatch.delenv(rel.ENV_VAR, raising=False)
    assert rel.enabled() is True            # default on

    for value in ("0", "false", "OFF", " no "):
        monkeypatch.setenv(rel.ENV_VAR, value)
        assert rel.enabled() is False

    for value in ("1", "true", "yes", "on", "typo"):
        monkeypatch.setenv(rel.ENV_VAR, value)
        assert rel.enabled() is True


# ─────────────────────────────────────────────────────────────────────────────
#  The one wiring: providers/llm_openai.py's non-streaming request
# ─────────────────────────────────────────────────────────────────────────────
# A stub standing in for httpx. It answers from a list: a `_Reply` is returned, an
# exception is raised, and every URL that was asked for is kept.
class _Reply:
    def __init__(self, status: int, body):
        self.status_code = status
        self.text = body if isinstance(body, str) else json.dumps(body)

    def json(self):
        return json.loads(self.text)


class _StubClient:
    def __init__(self, httpx_stub):
        self._stub = httpx_stub

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def post(self, url, headers=None, json=None):
        self._stub.asked.append(url)
        item = self._stub.answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class _StubHttpx:
    """Enough of the httpx module for one non-streaming request."""

    def __init__(self, answers):
        import httpx

        self.TransportError = httpx.TransportError
        self.answers = list(answers)
        self.asked = []

    def Client(self, **_kwargs):
        return _StubClient(self)


@pytest.fixture
def provider():
    httpx = pytest.importorskip("httpx")
    from providers.llm_openai import OpenAICompatLLM

    llm = OpenAICompatLLM({"base_url": "http://127.0.0.1:9/v1",
                           "model": "test-model", "timeout": 1.0})
    # No sleeping in tests: the policy is the seam, not a patched time.sleep.
    llm._retry_policy = rel.RetryPolicy(attempts=3, base_delay=0.0, max_delay=0.0)
    rel.DEFAULT_LOG.clear()
    yield llm
    rel.DEFAULT_LOG.clear()
    assert httpx  # the module really was importable, not skipped by accident


def test_the_provider_retries_a_503_and_then_answers(provider):
    provider._httpx = _StubHttpx([
        _Reply(503, "loading model"),
        _Reply(200, {"choices": [{"message": {"content": "ok"}}]}),
    ])

    text, calls = provider.complete([{"role": "user", "content": "hi"}])

    assert text == "ok"
    assert calls == []
    assert len(provider._httpx.asked) == 2
    assert rel.DEFAULT_LOG.summary()["total"] == 1
    assert rel.DEFAULT_LOG.recent(1)[0].operation == "llm.complete:test-model"


def test_the_provider_retries_a_dropped_connection(provider):
    import httpx

    provider._httpx = _StubHttpx([
        httpx.ConnectError("connection refused"),
        _Reply(200, {"choices": [{"message": {"content": "second time"}}]}),
    ])

    text, _calls = provider.complete([{"role": "user", "content": "hi"}])

    assert text == "second time"
    assert len(provider._httpx.asked) == 2


def test_the_provider_does_not_retry_a_400(provider):
    provider._httpx = _StubHttpx([
        _Reply(400, {"error": "model 'test-model' not found"}),
        _Reply(200, {"choices": [{"message": {"content": "never asked for"}}]}),
    ])

    with pytest.raises(RuntimeError) as caught:
        provider.complete([{"role": "user", "content": "hi"}])

    assert "400" in str(caught.value)
    assert len(provider._httpx.asked) == 1


def test_the_provider_reports_which_address_failed(provider):
    import httpx

    provider._httpx = _StubHttpx([httpx.ConnectError("nope")] * 3)

    with pytest.raises(Exception) as caught:
        provider.complete([{"role": "user", "content": "hi"}])

    assert "127.0.0.1:9" in str(caught.value)
    assert len(provider._httpx.asked) == 3      # three attempts, then the truth


def test_turning_the_switch_off_makes_one_request(provider, monkeypatch):
    monkeypatch.setenv(rel.ENV_VAR, "0")
    provider._httpx = _StubHttpx([
        _Reply(503, "loading"),
        _Reply(200, {"choices": [{"message": {"content": "never asked for"}}]}),
    ])

    with pytest.raises(RuntimeError):
        provider.complete([{"role": "user", "content": "hi"}])

    assert len(provider._httpx.asked) == 1


def test_the_switch_off_skips_the_breaker_as_well(provider, monkeypatch):
    provider._retry_policy = rel.RetryPolicy(attempts=1, base_delay=0.0)
    provider._httpx = _StubHttpx([_Reply(503, "down")] * 5)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            provider.complete([{"role": "user", "content": "hi"}])
    assert provider._breaker.state == "open"

    monkeypatch.setenv(rel.ENV_VAR, "0")
    provider._httpx.answers = [
        _Reply(200, {"choices": [{"message": {"content": "ok"}}]})
    ]

    text, _calls = provider.complete([{"role": "user", "content": "hi"}])

    assert text == "ok"                       # not CircuitOpenError
    assert len(provider._httpx.asked) == 6    # one more request, not zero


def test_five_dead_calls_in_a_row_open_the_breaker(provider):
    provider._retry_policy = rel.RetryPolicy(attempts=1, base_delay=0.0)
    provider._httpx = _StubHttpx([_Reply(503, "down")] * 6)

    for _ in range(5):
        with pytest.raises(RuntimeError):
            provider.complete([{"role": "user", "content": "hi"}])

    assert provider._breaker.state == "open"
    asked_before = len(provider._httpx.asked)

    with pytest.raises(rel.CircuitOpenError):
        provider.complete([{"role": "user", "content": "hi"}])

    assert len(provider._httpx.asked) == asked_before     # nothing was sent


def test_a_test_press_gets_one_answer_and_ignores_the_breaker(provider):
    provider._retry_policy = rel.RetryPolicy(attempts=1, base_delay=0.0)
    provider._httpx = _StubHttpx([_Reply(503, "down")] * 5)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            provider.complete([{"role": "user", "content": "hi"}])
    assert provider._breaker.state == "open"

    provider._httpx.answers = [
        _Reply(200, {"choices": [{"message": {"content": "ok"}}]})
    ]
    asked_before = len(provider._httpx.asked)

    text, _calls = provider.complete([{"role": "user", "content": "hi"}], retry=False)

    assert text == "ok"
    assert len(provider._httpx.asked) == asked_before + 1


def test_a_slow_request_is_not_retried_into_minutes(provider):
    # core/tasks/brain.py asks for one turn with a 120-second timeout. Three of
    # those would be six minutes before the task engine heard anything, so the
    # budget rule keeps it at one attempt.
    provider._httpx = _StubHttpx([
        _Reply(503, "down"),
        _Reply(200, {"choices": [{"message": {"content": "never asked for"}}]}),
    ])

    with pytest.raises(RuntimeError):
        provider.complete([{"role": "user", "content": "hi"}], timeout=120.0)

    assert len(provider._httpx.asked) == 1


def test_the_retry_budget_counts_the_backoff(provider):
    from providers.llm_openai import OpenAICompatLLM

    policy = rel.RetryPolicy()          # 3 attempts, 0.9375 s of backoff at most
    assert OpenAICompatLLM._fits_budget(policy, 10.0) is True
    assert OpenAICompatLLM._fits_budget(policy, 20.0) is False

    # 20 s x 3 is exactly the minute, so it only fits when there is no backoff
    # term to add; this is what pins the second half of the rule.
    without_backoff = rel.RetryPolicy(base_delay=0.0, max_delay=0.0)
    assert OpenAICompatLLM._fits_budget(without_backoff, 20.0) is True


def test_a_bad_request_does_not_open_the_breaker(provider):
    # A wrong key is a setting to fix, not an outage. The breaker must not turn
    # the useful "401 ..." into "resting for 30s".
    provider._httpx = _StubHttpx([_Reply(401, "bad key")] * 6)

    for _ in range(6):
        with pytest.raises(RuntimeError) as caught:
            provider.complete([{"role": "user", "content": "hi"}])
        assert "401" in str(caught.value)

    assert provider._breaker.state == "closed"
    assert provider._breaker.snapshot()["failures"] == 0
    assert len(provider._httpx.asked) == 6      # one attempt each, no retries


def test_a_503_is_still_a_plain_runtime_error(provider):
    from providers.llm_openai import _TRANSIENT_STATUS

    assert 503 in _TRANSIENT_STATUS
    provider._httpx = _StubHttpx([_Reply(503, "down")] * 3)

    with pytest.raises(RuntimeError) as caught:
        provider.complete([{"role": "user", "content": "hi"}])

    assert type(caught.value) is RuntimeError
    assert str(caught.value).startswith("503 ")


@pytest.mark.parametrize("status", [408, 429, 500, 502, 503, 504])
def test_every_status_in_the_transient_set_is_retried(provider, status):
    provider._httpx = _StubHttpx([
        _Reply(status, "try again"),
        _Reply(200, {"choices": [{"message": {"content": "ok"}}]}),
    ])

    text, _calls = provider.complete([{"role": "user", "content": "hi"}])

    assert text == "ok"
    assert len(provider._httpx.asked) == 2


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_a_status_outside_the_transient_set_is_not_retried(provider, status):
    provider._httpx = _StubHttpx([
        _Reply(status, "no"),
        _Reply(200, {"choices": [{"message": {"content": "never asked for"}}]}),
    ])

    with pytest.raises(RuntimeError):
        provider.complete([{"role": "user", "content": "hi"}])

    assert len(provider._httpx.asked) == 1


def test_probe_clears_the_breaker_and_asks_the_address_once(provider):
    provider._retry_policy = rel.RetryPolicy(attempts=1, base_delay=0.0)
    provider._httpx = _StubHttpx([_Reply(503, "down")] * 5)
    for _ in range(5):
        with pytest.raises(RuntimeError):
            provider.complete([{"role": "user", "content": "hi"}])
    assert provider._breaker.state == "open"

    provider._httpx = _StubHttpx([
        _Reply(200, {"choices": [{"message": {"content": "ok"}}]})
    ])
    ok, message = provider.probe(check_vision=False)

    assert ok and "Answered in" in message
    assert len(provider._httpx.asked) == 1     # one request, not three
    assert provider._breaker.state == "closed"


def test_an_open_breaker_does_not_teach_it_that_the_model_cannot_see(provider):
    def fail():
        raise Transient("down")

    provider._breaker = rel.CircuitBreaker("vision", failure_threshold=1)
    with pytest.raises(Transient):
        provider._breaker.call(fail)
    assert provider._breaker.state == "open"

    saved = {}
    assert provider.ensure_vision_known(save=saved.update) is False
    assert saved == {}                        # no false "cannot see" stored
    assert provider._vision_known == ""


def test_the_documented_defaults_are_the_real_ones(provider):
    policy = rel.RetryPolicy()
    assert (policy.attempts, policy.base_delay, policy.multiplier,
            policy.max_delay, policy.jitter) == (3, 0.25, 2.0, 2.0, 0.25)
    assert [policy.delay_for(n, rand=lambda: 0.5) for n in (1, 2)] == [0.25, 0.5]

    assert rel.FailureLog().capacity == 200

    breaker = provider._breaker.snapshot()
    assert (breaker["threshold"], breaker["cooldown"]) == (5, 30.0)


def test_the_ollama_native_shape_still_works(provider):
    provider.base = "http://127.0.0.1:11434/v1"
    provider._ollama_native = "http://127.0.0.1:11434/api/chat"
    provider._httpx = _StubHttpx([
        _Reply(200, {"message": {"content": "hello from ollama"}}),
    ])

    text, calls = provider.complete([{"role": "user", "content": "hi"}])

    assert text == "hello from ollama"
    assert calls == []
    assert provider._httpx.asked == ["http://127.0.0.1:11434/api/chat"]
