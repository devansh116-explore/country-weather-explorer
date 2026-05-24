# ANSWERS.md

## 1. How to run

**Prerequisites:** Python 3.11 or later (no pip installs — standard library only).

```bash
git clone https://github.com/youruser/country-weather-explorer.git
cd country-weather-explorer

# Single country with live weather
python3 app.py info Japan

# Country with spaces in name
python3 app.py info "New Zealand"

# Compare multiple countries side-by-side
python3 app.py compare India China "United States"

# List all countries in a region sorted by population
python3 app.py region Europe

# Run the full test suite (22 tests, no pytest needed)
python3 test_app.py
```

If Python 3.11 isn't the default on your machine, substitute `python3.11` for `python3`.

---

## 2. Stack choice

**Python 3 standard library only** — no third-party packages.

**Why this stack:**
- Zero install friction: `git clone` then run. No virtual env, no `pip install`, no
  version conflicts. This matters a lot for "fresh machine" portability.
- Python's `urllib`, `json`, `argparse`, and `unittest.mock` cover every requirement
  cleanly. Adding `requests` or `httpx` would be a net negative here — more surface
  area for no gain.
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

**Edge case: spaces in country names are not URL-encoded by default.**

**File:** `app.py`, `search_country()` function, line 57:

```python
encoded = urllib.parse.quote(query.strip())
url = f"{COUNTRIES_API}/name/{encoded}"
```

**What happens without this line:**
`search_country("New Zealand")` would build the URL
`https://restcountries.com/v3.1/name/New Zealand`, which is a malformed HTTP request.
Most servers (and Python's own `urllib`) reject or mangle URLs with literal spaces.
The REST Countries API returns a 400 or silently fails, and the user sees an unhelpful
crash or an empty result — even though "New Zealand" is obviously a valid country.

With `urllib.parse.quote`, the URL becomes
`https://restcountries.com/v3.1/name/New%20Zealand`, which is valid and returns the
correct result.

The test `test_spaces_in_name_encoded` in `test_app.py` (line 82) explicitly asserts
that the constructed URL contains `New%20Zealand` and no literal space character.

---

## 4. AI usage

**Tool used:** Claude (Anthropic)

**What I asked:**
1. "What is the WMO weather interpretation code table used by Open-Meteo?" — Claude gave
   me the full mapping of integer codes to human-readable conditions (e.g. `0 = Clear sky`,
   `95 = Thunderstorm`). I used this to build the `WMO_CODES` dict in `app.py` (lines 85–96).

2. "What's the correct Open-Meteo query string format to request current temperature,
   humidity, wind speed, and weather code in a single call?" — Claude gave me the
   parameter names (`current`, `wind_speed_unit`, `timezone`). I verified these against
   the Open-Meteo docs and kept them as-is since they matched exactly.

3. "How should I handle urllib HTTPError vs URLError differently for retry logic?" —
   Claude explained that `HTTPError` is a subclass of `URLError` and carries a `.code`
   attribute, so I can branch on `e.code < 500` to decide whether to retry. I used this
   insight in `fetch_json()` (lines 35–47).

**What I changed about the AI output (point 3 specifically):**
Claude's initial suggestion used a blanket `except Exception` which would swallow
`KeyboardInterrupt` and `SystemExit` — a well-known Python anti-pattern. I changed it
to catch only `urllib.error.HTTPError`, `urllib.error.URLError`, and `TimeoutError`
explicitly. This lets Ctrl-C propagate correctly and reach the `KeyboardInterrupt` handler
in `main()` instead of being silently eaten inside the retry loop.

---

## 5. Honest gap

**What isn't good enough:** The `compare` command always hits both APIs sequentially — one
REST Countries call then one Open-Meteo call per country, in series. For five countries
that's up to ten round-trip requests happening one after the other. On a slow connection
this is noticeably sluggish.

**What I'd do with another day:** Switch the weather fetches inside `cmd_compare` to run
concurrently using `concurrent.futures.ThreadPoolExecutor`. The country lookups can't
easily be parallelised because the REST Countries search endpoint doesn't accept a batch
of names, but the weather calls are fully independent and would complete in the time of
the single slowest request rather than the sum of all of them. I'd also add a `--timeout`
flag so users can trade accuracy for speed on flaky connections.
