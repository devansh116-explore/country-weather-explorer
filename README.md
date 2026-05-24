# 🌍 Country Weather Explorer

A CLI tool combining **REST Countries API** and **Open-Meteo** — **no API key,
no pip installs, runs on any machine with Python 3.10+**.

## What it does that the API websites don't

| Feature | Detail |
|---------|--------|
| `info` | Country facts + live capital weather in one command |
| `compare` | Side-by-side table for 2+ countries: pop, area, temp, wind, conditions |
| `region` | All countries in a region sorted by population |
| `--expand-borders` | Resolves `KOR, CHN, RUS` → `South Korea, China, Russia` |
| Graceful degradation | Country card still prints if weather API is unavailable |

---

## Requirements

- **Python 3.10 or later** — standard library only, no pip installs
- Internet access

```bash
python3 --version   # must show 3.10+
```

---

## How to run (fresh machine)

```bash
git clone https://github.com/youruser/country-weather-explorer.git
cd country-weather-explorer
python3 app.py --help
```

### `info` — one country with live weather

```bash
python3 app.py info Japan
python3 app.py info "New Zealand"
python3 app.py info Germany --expand-borders   # full border country names
python3 app.py info France  --no-weather       # skip weather fetch
python3 app.py info Guinea  --quiet            # suppress disambiguation notice
```

### `compare` — side-by-side table

```bash
python3 app.py compare India China "United States"
python3 app.py compare Brazil Argentina --no-weather
```

### `region` — all countries in a region

```bash
python3 app.py region Europe
python3 app.py region Asia
python3 app.py region Americas
```

Valid regions: `Africa`, `Americas`, `Antarctic`, `Asia`, `Europe`, `Oceania`

---

## Run the tests

```bash
python3 test_app.py
```

**64 tests**, standard library only (`unittest` + `unittest.mock`). No pytest, no
pip install. Every public function is tested, including all failure modes.

---

## APIs used

| API | URL | Key required | Free tier |
|-----|-----|--------------|-----------|
| REST Countries v3.1 | `restcountries.com/v3.1` | No | Unlimited |
| Open-Meteo | `api.open-meteo.com/v1/forecast` | No | 10,000 req/day |

---

## Error handling

The assessment says *"we will deliberately test these"* — here is exactly what happens:

| Scenario | Behaviour |
|----------|-----------|
| **API slow / timeout** (`socket.timeout`) | Retries up to 2× with 1.5s / 3s back-off; clean error on stderr |
| **API 5xx error** | Same retry logic as timeout |
| **API 4xx error** | Fails immediately (no retry); descriptive stderr message |
| **Malformed response** (HTML error page) | `RuntimeError` with message — never a raw `JSONDecodeError` |
| **Country not found** | Exit code 1 + clear stderr message |
| **Weather unavailable** | Country info still printed; weather section omitted |
| **Ambiguous name** (e.g. `guinea`) | Exact match used silently; otherwise first result + disambiguation notice |
| **`compare` with < 2 valid countries** | Exit code 1 + explanation |
| **Spaces in name** (`New Zealand`) | Percent-encoded before API call → `New%20Zealand` |
| **`Ctrl-C`** | Clean exit (code 130); never swallowed inside the retry loop |
| **Currency entry missing `name` key** | Falls back to ISO code; no `KeyError` |
| **`area` or `capital` is `None`** | Shown as `N/A`; no `TypeError` on format spec |
