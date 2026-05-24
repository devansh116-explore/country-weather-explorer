# 🌍 Country Weather Explorer

A CLI tool that combines **REST Countries API** and **Open-Meteo** to give rich,
comparative country data with live weather — **no API key, no pip installs**.

## What it does that the API websites don't

- **Compare** multiple countries side-by-side in one table (population, area, temperature, wind, conditions)
- **Info** — live weather for a country's capital alongside its factual data in one command
- **Expand borders** — resolve ISO codes to full country names (`KOR` → `South Korea`)
- **Region** — list all countries in a region, sorted by population
- Graceful degradation: country info still prints if weather is unavailable

---

## Requirements

- **Python 3.10 or later** (standard library only — no pip installs needed)
- Internet access

Verify:
```bash
python3 --version   # must be 3.10+
```

---

## How to run (fresh machine)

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
python3 app.py info Germany --expand-borders   # full border country names
python3 app.py info France --no-weather        # skip weather fetch
```

#### `compare` — Side-by-side table for two or more countries
```bash
python3 app.py compare India China "United States"
python3 app.py compare Brazil Argentina --no-weather
```

#### `region` — All countries in a region, sorted by population
```bash
python3 app.py region Europe
python3 app.py region Asia
python3 app.py region Africa
```

---

## Run the tests

```bash
python3 test_app.py
```

39 tests, standard library only (`unittest` + `unittest.mock`). No pytest needed.

---

## APIs used

| API | Base URL | Auth | Free tier |
|-----|----------|------|-----------|
| REST Countries v3.1 | `https://restcountries.com/v3.1` | None | Unlimited |
| Open-Meteo | `https://api.open-meteo.com/v1/forecast` | None | 10,000 req/day |

Both are completely free and require no registration or API key.

---

## Error handling (the assessment says "we will deliberately test these")

| Scenario | Behaviour |
|----------|-----------|
| API timeout (`socket.timeout`) | Retries up to 2× with back-off; clean error message |
| API 5xx error | Same retry logic |
| API 4xx error | Fails immediately (no retry); clean error message |
| Malformed/HTML API response | `RuntimeError` with message, not a `JSONDecodeError` crash |
| Country not found | Exit code 1, descriptive stderr message |
| Weather fetch fails | Country info still prints; weather section omitted |
| Ambiguous country name | Exact match used if found; otherwise first result + notice |
| `compare` with < 2 valid countries | Exit code 1 with explanation |
| Spaces in country name | URL-encoded before API call (`New Zealand` → `New%20Zealand`) |
| Keyboard interrupt (Ctrl-C) | Clean exit (code 130), not swallowed by retry loop |
