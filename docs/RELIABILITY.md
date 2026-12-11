# Reliability layer

`core/reliability.py` holds the small pieces the LLM path uses when a request
fails: a retry with backoff, a circuit breaker, and a bounded log of what went
wrong. It uses nothing outside the Python standard library and knows nothing
about Gemini, httpx, Qt or Windows, so it runs and is tested anywhere.

## What is in the module

`retry()` is a decorator and `call_with_retry()` is the same loop for a single
call. Both take a `retry_on` predicate, and only that predicate decides whether
an exception is tried again. Nothing is guessed from the message text, so a
`KeyError` in parsing code is never retried by accident. Waits double from
`base_delay` up to `max_delay` and carry `jitter` so several callers do not retry
in lockstep. `sleep` is a parameter, which is how the tests check the backoff
without waiting for it.

`CircuitBreaker` is closed, open or half-open. Five failed calls in a row open
it, every call is refused with `CircuitOpenError` while it is open, and after
the cooldown one probe decides whether it closes again or reopens. The caller
passes a `count` predicate when only some failures should count, which is how
the provider keeps a wrong key from looking like an outage. The clock is a
parameter for the same reason, and all state sits behind a lock. One limit worth
knowing: a probe that never returns leaves the breaker half-open and later calls
are refused until it does. The timeout on the call underneath is what bounds
that.

`call_with_timeout()` runs a blocking call on a daemon thread and waits a fixed
number of seconds. On success the thread has already finished, so nothing is
left behind. On a timeout the thread cannot be killed and is left to finish,
which is why this is for libraries that offer no timeout of their own. Nothing
in the app calls it yet: the provider path passes `timeout=` to httpx instead.

`FailureLog` keeps the last 200 failed attempts by default: timestamp,
operation, attempt number, exception class and the first 200 characters of the
message. `health()` reads it alongside every live breaker.

## Where it is wired in

One place: `providers/llm_openai.py`. `OpenAICompatLLM._post_json` is the single
non-streaming HTTP request behind `complete()`, and `complete()` is what
`core/gemini.py`'s model ladder and `core/tasks/brain.py` call when they need one
answer with no streaming.

Before this, a 503 while LM Studio was loading a model, or a read timeout on a
busy local server, came back as an ordinary failure. The ladder above treated
that as a dead rung and rested a model that was healthy a second later. Now the
request gets three attempts with 0.25s and 0.5s between them, under a second in
total at the jittered maximum, and only for failures that can pass: 408, 429,
500, 502, 503, 504 and the transport errors httpx raises.

Nothing else changes shape. A 400 or a 401 is raised on the first attempt, as
the same plain `RuntimeError` with the same `"<code> <detail>"` message this file
always produced, and a bug in this code keeps its own exception type.

Five failed `complete()` calls in a row open that endpoint's breaker for 30
seconds, so a server that is down stops costing three requests per call. Only
failures that can pass are counted: a run of 401s is a key to fix, not an
outage, and it must not hide the real error behind "resting for 30s". The
breaker belongs to the provider instance, and `providers/registry.py` caches
instances by configuration, so it survives between calls and starts fresh when
the model or address is changed in the panel.

If three attempts plus the backoff between them would take more than a minute,
the request is not retried at all. In practice the cut-off is a timeout of 20
seconds or more, which is what `core/tasks/brain.py` asks for: three attempts at
120 seconds are six minutes before the task engine hears anything, longer than
it waits before requeueing a transient failure anyway.

`probe()`, the TEST button in the provider panel, passes `retry=False`. Somebody
pressing it wants one answer about the address as it is now, not three attempts
and a breaker that may still be resting from before they fixed it. When the
address answers, `probe()` clears the breaker, so the vision check that follows
and the next normal call both go through.

The other two places were considered and left alone. `core/gemini.py` already
has a ladder and a cooldown of its own, and a retry underneath it would make a
bad rung take longer to fall past. Nothing in the Python code imports
`core/llm_client.py`, although the docs still describe it, so a change there
would have altered nothing at runtime.

## Turning it off

    JARVIS_RELIABILITY=0

Any of `0`, `false`, `no` or `off`, in any case, turns retries and breakers off;
`complete()` then makes exactly one request, as it did before. The value is read
per call, so it can be set for one process without editing settings or
`config/api_keys.json`.

## Reading the failure log

From a REPL, a diagnostics command, or a future panel:

```python
from core import reliability

report = reliability.health()
report["log"]["total"]          # every failed attempt recorded
report["log"]["recovered"]      # failures a retry then got past
report["log"]["by_operation"]   # {"llm.complete:qwen3:8b": 4, ...}
report["breakers"]              # [{"name": "llm:http://...", "state": "open", ...}]

for record in reliability.DEFAULT_LOG.recent(5):   # newest first
    print(record.as_dict())
```

One record reads like
`{"when": "2026-12-12T00:10:03+00:00", "operation": "llm.complete:qwen3:8b",
"attempt": 2, "error": "ConnectError", "detail": "All connection attempts failed
(at http://127.0.0.1:11434/v1)"}`.

The buffer lives in memory and dies with the process. Nothing is written to disk.

## What it deliberately does not do

Streaming is not retried. `chat()` yields text as it arrives and the pipeline
starts speaking it, so a retry would repeat part of an answer the user already
heard.

A timeout on the socket is still httpx's job. It gets `timeout=` on every
request, and `call_with_timeout()` exists for the cases where that is not
possible.

Whether a failure is retryable stays the caller's decision. A library that
guessed would hide bugs, so every call site supplies the predicate.

None of this is a repair. A retry covers a server restarting; it cannot make a
wrong model name right, and the failure log records the attempt either way.

## Tests

    python3 -m pytest tests/test_reliability_layer.py -q

58 tests. Nothing touches the network and no retry wait is real: the backoff is
checked arithmetically, the breaker's clock is a list the test moves forward,
and the provider tests replace the httpx module with a stub that answers from a
list. The only real waits are the 0.3 seconds the timeout test spends proving a
timeout and a 10 ms sleep between thread checks.

CI installs pytest and runs this file on all three runners. The rest of `tests/`
is still unittest, which CI runs as it always did.
