# 🌍 Country Weather Explorer

A CLI tool that combines **REST Countries API** and **Open-Meteo** to give rich, comparative country data with live weather — no API key required.

## What it does that the API websites don't

- Compare multiple countries side-by-side in a single table (population, area, temperature, wind, conditions)
- See live weather for a country's capital instantly alongside its factual data
- Filter and list all countries in a region, sorted by population
- No sign-up, no key, runs offline-first with graceful degradation

---

## Requirements

- **Python 3.11+** (uses standard library only — no pip installs)
- Internet access (to reach the two free APIs)

Verify your Python version:
```bash
python3 --version
```

---

## How to run

```bash
git clone https://github.com/youruser/country-weather-explorer.git
cd country-weather-explorer
python3 app.py --help
```

### Commands

#### `info` — Details + live weather for one country
```bash
python3 app.py info Japan
python3 app.py info "New Zealand"
python3 app.py info Germany --no-weather    # skip weather fetch
```

#### `compare` — Side-by-side table for two or more countries
```bash
python3 app.py compare India China "United States"
python3 app.py compare Brazil Argentina --no-weather
```

#### `region` — List all countries in a region (sorted by population)
```bash
python3 app.py region Europe
python3 app.py region Asia
python3 app.py region Africa
```

---

## Run the test suite

```bash
python3 test_app.py
```

All 22 tests use only the standard library (`unittest` + `unittest.mock`) — no pytest needed.

---

## APIs used

| API | Base URL | Auth | Rate limit |
|-----|----------|------|-----------|
| REST Countries v3.1 | `https://restcountries.com/v3.1` | None | ~100 req/min |
| Open-Meteo | `https://api.open-meteo.com/v1/forecast` | None | 10,000 req/day |

Both are completely free and require no registration.

---

## Error handling (deliberately tested)

| Scenario | Behaviour |
|----------|-----------|
| API timeout | Retries up to 2× with exponential back-off; shows clear error |
| API 5xx error | Same retry logic as timeout |
| API 4xx error | Fails immediately (no retry); shows clean message |
| Country not found | Returns exit code 1 with a descriptive error |
| Weather unavailable | Country info still displayed; weather section omitted |
| Ambiguous country name | Lists matches and picks the best one |
| Bad input (< 2 countries for compare) | Returns exit code 1 with instruction |
| Spaces in country name | URL-encoded correctly before API call |
| Keyboard interrupt | Clean exit (code 130) |
