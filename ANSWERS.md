# ANSWERS.md

## 1. How to run

**Prerequisites:** Python 3.10 or later. No pip installs — standard library only.

```bash
git clone https://github.com/youruser/country-weather-explorer.git
cd country-weather-explorer

# Single country with live weather
python3 app.py info Japan

# Multi-word country name
python3 app.py info "New Zealand"

# Resolve border codes to full country names (extra API calls)
python3 app.py info Germany --expand-borders

# Skip weather fetch
python3 app.py info France --no-weather

# Side-by-side comparison table
python3 app.py compare India China "United States"

# All countries in a region, sorted by population
python3 app.py region Europe

# Full test suite — 64 tests, no pytest needed
python3 test_app.py
```

Verify your Python version first: `python3 --version` (must be 3.10+).

---

## 2. Stack choice

**Python 3 standard library only** — zero third-party dependencies.

**Why:**
- Zero install friction on a fresh machine. `git clone` then run — no `pip install`,
  no virtual env, no version conflicts. That constraint comes directly from the README
  requirement.
- `urllib`, `json`, `argparse`, `socket`, and `unittest.mock` cover every requirement
  without additional surface area. Adding `requests` or `httpx` would be a
  net negative here.
- `argparse` gives proper `--help`, subcommands, type checking, and error messages
  for free. Building that by hand would be error-prone and untestable.
- `unittest` ships with Python and supports mocking without external packages, so the
  test suite has the same zero-install guarantee as the app itself.

**A worse choice — Node.js/TypeScript with `axios` + `commander`:**
Requires `npm install` before the tool runs at all, plus a build step if TypeScript
is used. That's two extra failure modes ("npm not found", version mismatches) before
the user even tries the tool. For a CLI that reads from two HTTP APIs and prints to
stdout, Python's standard library is the tightest possible fit.

---

## 3. One real edge case

**`urllib.request.urlopen` raises `socket.timeout`, not `TimeoutError`, when its
timeout fires — and these are distinct exception types below Python 3.11.**

**File:** `app.py`, `fetch_json()`, line 65:

```python
except (socket.timeout, TimeoutError) as e:
    # socket.timeout is what urllib raises on timeout;
    # TimeoutError is kept for test-mock compatibility.
    last_error = e
```

**What happens without `socket.timeout` in that clause:**

When `urllib.request.urlopen(req, timeout=10)` hits the time limit it raises
`socket.timeout` (a subclass of `OSError`), *not* the built-in `TimeoutError`.
If only `TimeoutError` is caught, the exception escapes all three `except` blocks,
bypasses the retry loop entirely, and reaches the user as a raw traceback:

```
  File ".../urllib/request.py", line 1348, in do_open
    raise URLError(err)
socket.timeout: timed out
```

With both caught, the user sees the clean, retry-aware message:

```
⚠️  Could not fetch weather: API request failed after 3 attempt(s): timed out
```

**Verified by test:** `test_socket_timeout_caught` in `test_app.py` (line 172)
explicitly raises `socket.timeout` (not `TimeoutError`) and asserts it produces
a `RuntimeError`, not an uncaught propagation.

---

## 4. AI usage

**Tool used:** Claude (Anthropic)

**What I asked and used:**

1. *"What is the WMO weather interpretation code table used by Open-Meteo?"*
   Claude gave me the integer → string mapping (e.g. `0 = Clear sky`,
   `95 = Thunderstorm`). Used verbatim to build `WMO_CODES` in `app.py`
   (lines 149–158), then verified against the Open-Meteo documentation.

2. *"What query parameters does Open-Meteo use to fetch current temperature,
   humidity, wind speed, and weather code in one call?"*
   Claude gave me `current`, `wind_speed_unit`, and `timezone`. These matched
   the docs exactly so I kept them as-is.

3. *"How should urllib HTTPError vs URLError be handled differently for retry
   logic, and how does urllib signal a timeout?"*
   Claude explained the `HTTPError` / `URLError` inheritance tree and suggested
   branching on `e.code < 500`. It also mentioned catching `TimeoutError`.

**What I changed about the AI output (item 3):**

Claude's suggestion had two problems I fixed:

- It caught only `TimeoutError`, not `socket.timeout`. On real network calls
  `urllib` raises `socket.timeout` (an `OSError` subclass). `TimeoutError` is
  only raised in controlled environments like test mocks. Without `socket.timeout`
  the retry loop silently misses real timeouts on slow connections.

- It used a broad `except Exception` outer clause. `Exception` is a superclass of
  `KeyboardInterrupt` only in Python 2; in Python 3, `KeyboardInterrupt` derives
  from `BaseException`, so it propagates fine. But `except Exception` would still
  catch unexpected exceptions (e.g. `MemoryError`) that should terminate the
  program. I replaced it with the three specific types we actually expect:
  `HTTPError`, `URLError`, and `(socket.timeout, TimeoutError)`.

---

## 5. Honest gap

**What isn't good enough:** `compare` fetches countries and weather strictly
sequentially. Five countries → up to ten round-trip requests, one after the other.
On a slow connection (or behind the assessment's deliberately slow proxy) this is
noticeably sluggish.

**What I'd do with another day:** Parallelise the weather calls using
`concurrent.futures.ThreadPoolExecutor`. The country lookups can't easily be
batched because the REST Countries search endpoint accepts only one name at a time,
but weather requests are completely independent — all N calls could complete in
the time of the single slowest one rather than the sum of all of them. I'd also
add a `--timeout` flag so users can trade some resilience for speed.
