# ANSWERS.md

## 1. How to run

**Prerequisites:** Python 3.10 or later (no pip installs — standard library only).

```bash
git clone https://github.com/youruser/country-weather-explorer.git
cd country-weather-explorer

# Single country with live weather
python3 app.py info Japan

# Country with spaces in name
python3 app.py info "New Zealand"

# Resolve border codes to full names (extra API calls)
python3 app.py info Germany --expand-borders

# Compare multiple countries side-by-side
python3 app.py compare India China "United States"

# List all countries in a region sorted by population
python3 app.py region Europe

# Run the full test suite (39 tests, no pytest needed)
python3 test_app.py
```

If Python 3.10 isn't the default on your machine, substitute `python3.10` (or later) for `python3`.

---

## 2. Stack choice

**Python 3 standard library only** — no third-party packages.

**Why this stack:**
- Zero install friction: `git clone` then run. No virtual env, no `pip install`, no
  version conflicts. This matters a lot for "fresh machine" portability.
- Python's `urllib`, `json`, `argparse`, `socket`, and `unittest.mock` cover every
  requirement cleanly. Adding `requests` or `httpx` would be a net negative here —
  more surface area for no gain.
- `argparse` gives proper `--help`, subcommands, and error messages essentially for free.
- `unittest` ships with Python and supports mocking without external dependencies, so the
  test suite works the same way: clone and run.

**A worse choice — Node.js/TypeScript with `axios` + `commander`:**
Not because Node is bad, but because it would require `npm install` before the tool
runs at all, plus a build step if TypeScript is used. That's two extra failure points
("npm not found", version mismatches) before the user can even try the tool. For a
zero-dependency CLI that reads from HTTP APIs and prints to stdout, Python's standard
library is the tightest fit.

---

## 3. One real edge case

**Edge case: `urllib.request.urlopen` raises `socket.timeout`, not `TimeoutError`,
when its timeout fires — and these are different exception types below Python 3.11.**

**File:** `app.py`, `fetch_json()`, line 60:

```python
except (socket.timeout, TimeoutError) as e:
    # socket.timeout is what urllib actually raises on timeout;
    # TimeoutError is kept for compatibility with mocks/tests.
    last_error = e
```

**What happens without this line:**
When `urllib.request.urlopen(req, timeout=10)` hits the time limit it raises
`socket.timeout` (a subclass of `OSError`), *not* the built-in `TimeoutError`.
If only `TimeoutError` is caught, the exception falls through the handler on real
network calls and produces a raw, user-hostile traceback:

```
socket.timeout: timed out
```

instead of:

```
⚠️  Could not fetch weather: API request failed after 2 attempt(s): timed out
```

The test `test_socket_timeout_is_caught` in `test_app.py` (line 72) explicitly
exercises `socket.timeout` (not `TimeoutError`) to verify this is handled correctly.

---

## 4. AI usage

**Tool used:** Claude (Anthropic)

**What I asked:**
1. "What is the WMO weather interpretation code table used by Open-Meteo?" — Claude gave
   me the mapping of integer codes to human-readable conditions (e.g. `0 = Clear sky`,
   `95 = Thunderstorm`). I used this to build the `WMO_CODES` dict in `app.py`
   (lines 124–133).

2. "What's the correct Open-Meteo query string format to request current temperature,
   humidity, wind speed, and weather code in a single call?" — Claude gave me the
   parameter names (`current`, `wind_speed_unit`, `timezone`). I verified these against
   the Open-Meteo docs and kept them as-is since they matched exactly.

3. "How should I handle urllib HTTPError vs URLError differently for retry logic?" —
   Claude explained that `HTTPError` is a subclass of `URLError` and carries a `.code`
   attribute, so I can branch on `e.code < 500` to decide whether to retry. It also
   mentioned catching `TimeoutError`. I used this in `fetch_json()` (lines 46–62).

**What I changed about the AI output (point 3 specifically):**
Claude's initial suggestion caught `TimeoutError` as the timeout exception and used a
blanket `except Exception` outer clause. I changed it in two ways:

1. Added `socket.timeout` alongside `TimeoutError` — because `urllib.request.urlopen`
   actually raises `socket.timeout` (not `TimeoutError`) when the timeout fires.
   Claude's version would silently miss real network timeouts.

2. Replaced `except Exception` with specific exception types only
   (`HTTPError`, `URLError`, `socket.timeout`, `TimeoutError`). A blanket
   `except Exception` swallows `KeyboardInterrupt` and `SystemExit`, which are both
   `BaseException` subclasses — meaning Ctrl-C would be silently eaten inside the
   retry loop rather than reaching the handler in `main()`.

---

## 5. Honest gap

**What isn't good enough:** The `compare` command fetches countries and weather
sequentially — one REST Countries call then one Open-Meteo call per country, in series.
For five countries that's up to ten round-trip requests happening one after the other.
On a slow connection this is noticeably sluggish.

**What I'd do with another day:** Switch the weather fetches inside `cmd_compare` to run
concurrently using `concurrent.futures.ThreadPoolExecutor`. The country lookups can't
easily be parallelised because the REST Countries search endpoint doesn't accept a batch
of names, but the weather calls are fully independent and would complete in the time of
the single slowest request rather than the sum of all of them. I'd also add a
`--timeout` flag so users can trade accuracy for speed on flaky connections.
