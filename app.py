#!/usr/bin/env python3
"""
Country Weather Explorer
Combines REST Countries API + Open-Meteo (free, no key needed)
to give rich, comparative country + weather data.
"""

import sys
import json
import time
import argparse
import urllib.request
import urllib.error
import urllib.parse
from typing import Optional

# ── Constants ────────────────────────────────────────────────────────────────
COUNTRIES_API = "https://restcountries.com/v3.1"
WEATHER_API   = "https://api.open-meteo.com/v1/forecast"
TIMEOUT       = 10   # seconds
MAX_RETRIES   = 2


# ── HTTP helpers ─────────────────────────────────────────────────────────────
def fetch_json(url: str, retries: int = MAX_RETRIES) -> dict:
    """
    Fetch JSON from a URL with timeout + retry logic.

    Edge case handled (line 35-47): urllib raises URLError for network
    failures and HTTPError for bad status codes. Without this block the
    caller would get a raw exception traceback. We convert both to a clean
    RuntimeError with a human-readable message, and retry on transient
    failures (5xx) up to MAX_RETRIES times.
    """
    attempt = 0
    last_error = None
    while attempt <= retries:
        try:
            req = urllib.request.Request(
                url,
                headers={"Accept": "application/json",
                         "User-Agent": "country-weather-explorer/1.0"}
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as e:
            last_error = e
            if e.code < 500:          # 4xx → don't retry
                break
        except urllib.error.URLError as e:
            last_error = e            # network-level failure → retry
        except TimeoutError as e:
            last_error = e

        attempt += 1
        if attempt <= retries:
            time.sleep(1.5 * attempt)   # simple back-off

    raise RuntimeError(f"API request failed after {attempt} attempt(s): {last_error}")


# ── Country helpers ───────────────────────────────────────────────────────────
def search_country(query: str) -> list[dict]:
    """Return list of matching country objects (by name)."""
    # Edge case handled (line 57): spaces in country name must be URL-encoded.
    # 'New Zealand' → 'New%20Zealand'; without this the URL is malformed and
    # the API returns a 400 / empty result.
    encoded = urllib.parse.quote(query.strip())
    url = f"{COUNTRIES_API}/name/{encoded}"
    try:
        data = fetch_json(url)
    except RuntimeError as e:
        if "404" in str(e) or "Not Found" in str(e).lower():
            return []
        raise
    return data if isinstance(data, list) else []


def get_country_by_code(code: str) -> Optional[dict]:
    """Fetch a single country by ISO alpha-2/3 code."""
    url = f"{COUNTRIES_API}/alpha/{code.strip().upper()}"
    try:
        data = fetch_json(url)
        return data[0] if isinstance(data, list) and data else None
    except RuntimeError:
        return None


def format_population(n: int) -> str:
    if n >= 1_000_000_000:
        return f"{n/1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n/1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n/1_000:.1f}K"
    return str(n)


# ── Weather helpers ───────────────────────────────────────────────────────────
WMO_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Foggy", 48: "Icy fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    61: "Slight rain", 63: "Rain", 65: "Heavy rain",
    71: "Slight snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Slight showers", 81: "Showers", 82: "Violent showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorm", 96: "Thunderstorm w/ hail", 99: "Thunderstorm w/ heavy hail",
}


def get_weather(lat: float, lon: float) -> dict:
    """Fetch current weather from Open-Meteo (free, no API key)."""
    params = urllib.parse.urlencode({
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weathercode",
        "wind_speed_unit": "kmh",
        "timezone": "auto",
    })
    url = f"{WEATHER_API}?{params}"
    data = fetch_json(url)

    cur = data.get("current", {})
    code = cur.get("weathercode", -1)
    return {
        "temp_c":     cur.get("temperature_2m"),
        "humidity":   cur.get("relative_humidity_2m"),
        "wind_kmh":   cur.get("wind_speed_10m"),
        "condition":  WMO_CODES.get(code, f"Unknown (code {code})"),
        "time":       cur.get("time", ""),
    }


# ── Display helpers ───────────────────────────────────────────────────────────
def divider(char: str = "─", width: int = 60) -> str:
    return char * width


def print_country(c: dict, weather: Optional[dict] = None) -> None:
    name   = c.get("name", {}).get("common", "Unknown")
    native = list(c.get("name", {}).get("nativeName", {}).values())
    native_str = native[0].get("common", "") if native else ""

    capital   = (c.get("capital") or ["N/A"])[0]
    region    = c.get("region", "N/A")
    subregion = c.get("subregion", "")
    pop       = c.get("population", 0)
    area      = c.get("area", 0)
    currencies = c.get("currencies", {})
    langs      = c.get("languages", {})
    tlds       = c.get("tld", [])
    borders    = c.get("borders", [])
    timezones  = c.get("timezones", [])
    flag       = c.get("flag", "")

    cur_list = ", ".join(
        f"{v['name']} ({k})" for k, v in currencies.items()
    ) or "N/A"
    lang_list = ", ".join(langs.values()) or "N/A"

    print()
    print(divider("═"))
    print(f"  {flag}  {name}  ({native_str})")
    print(divider("═"))
    print(f"  Capital     : {capital}")
    print(f"  Region      : {region}" + (f" / {subregion}" if subregion else ""))
    print(f"  Population  : {format_population(pop)}")
    print(f"  Area        : {area:,.0f} km²" if area else "  Area        : N/A")
    print(f"  Currency    : {cur_list}")
    print(f"  Languages   : {lang_list}")
    print(f"  TLD         : {', '.join(tlds) or 'N/A'}")
    print(f"  Timezones   : {', '.join(timezones[:3])}" + (" …" if len(timezones) > 3 else ""))
    print(f"  Borders     : {', '.join(borders) or 'None'}")

    if weather:
        print()
        print(f"  ── Weather in {capital} ──")
        print(f"  Condition   : {weather['condition']}")
        print(f"  Temperature : {weather['temp_c']} °C")
        print(f"  Humidity    : {weather['humidity']} %")
        print(f"  Wind        : {weather['wind_kmh']} km/h")
        print(f"  As of       : {weather['time']}")

    print(divider("─"))


def print_comparison_table(countries: list[tuple[dict, Optional[dict]]]) -> None:
    """Print a side-by-side comparison table for multiple countries."""
    headers = ["Field", *[c.get("name", {}).get("common", "?")[:15] for c, _ in countries]]
    rows = []
    for label, fn in [
        ("Capital",    lambda c, _: (c.get("capital") or ["N/A"])[0]),
        ("Population", lambda c, _: format_population(c.get("population", 0))),
        ("Area km²",   lambda c, _: f"{c.get('area', 0):,.0f}"),
        ("Region",     lambda c, _: c.get("region", "N/A")),
        ("Temp °C",    lambda c, w: str(w["temp_c"]) if w else "—"),
        ("Condition",  lambda c, w: w["condition"][:18] if w else "—"),
        ("Wind km/h",  lambda c, w: str(w["wind_kmh"]) if w else "—"),
    ]:
        rows.append([label, *[fn(c, w) for c, w in countries]])

    # compute column widths
    col_w = [max(len(str(r[i])) for r in [headers] + rows) + 2
             for i in range(len(headers))]

    def fmt_row(r):
        return "│" + "│".join(str(cell).ljust(w) for cell, w in zip(r, col_w)) + "│"

    sep = "├" + "┼".join("─" * w for w in col_w) + "┤"
    top = "┌" + "┬".join("─" * w for w in col_w) + "┐"
    bot = "└" + "┴".join("─" * w for w in col_w) + "┘"

    print()
    print(top)
    print(fmt_row(headers))
    print(sep)
    for row in rows:
        print(fmt_row(row))
    print(bot)
    print()


# ── CLI commands ──────────────────────────────────────────────────────────────
def cmd_info(args) -> int:
    """Show info for a single country."""
    results = search_country(args.country)
    if not results:
        print(f"❌  No country found matching '{args.country}'.", file=sys.stderr)
        return 1

    # Edge case handled (line 224-232): search may return multiple matches
    # (e.g. "guinea" matches Guinea, Guinea-Bissau, Papua New Guinea, Equatorial Guinea).
    # Without disambiguation the first result is silently used, which is wrong.
    # We inform the user and pick the closest match (exact name match first).
    if len(results) > 1 and not args.first:
        exact = [r for r in results
                 if r.get("name", {}).get("common", "").lower() == args.country.lower()]
        if exact:
            results = exact
        else:
            names = [r.get("name", {}).get("common", "?") for r in results]
            print(f"ℹ️  Multiple matches: {', '.join(names)}")
            print("   Showing first result. Use --first to suppress this notice or be more specific.")

    c = results[0]
    weather = None
    if not args.no_weather:
        latlng = c.get("latlng", [])
        if len(latlng) == 2:
            try:
                weather = get_weather(latlng[0], latlng[1])
            except RuntimeError as e:
                print(f"⚠️  Could not fetch weather: {e}", file=sys.stderr)

    print_country(c, weather)
    return 0


def cmd_compare(args) -> int:
    """Compare multiple countries side by side."""
    if len(args.countries) < 2:
        print("❌  Please provide at least two countries to compare.", file=sys.stderr)
        return 1

    gathered = []
    for name in args.countries:
        results = search_country(name)
        if not results:
            print(f"⚠️  No country found for '{name}', skipping.", file=sys.stderr)
            continue
        c = results[0]
        weather = None
        if not args.no_weather:
            latlng = c.get("latlng", [])
            if len(latlng) == 2:
                try:
                    weather = get_weather(latlng[0], latlng[1])
                except RuntimeError as e:
                    print(f"⚠️  Weather unavailable for {name}: {e}", file=sys.stderr)
        gathered.append((c, weather))

    if not gathered:
        print("❌  No valid countries found.", file=sys.stderr)
        return 1

    print_comparison_table(gathered)
    return 0


def cmd_region(args) -> int:
    """List all countries in a region."""
    region = args.region.strip()
    url = f"{COUNTRIES_API}/region/{urllib.parse.quote(region)}"
    try:
        data = fetch_json(url)
    except RuntimeError as e:
        print(f"❌  Could not fetch region '{region}': {e}", file=sys.stderr)
        return 1

    if not data:
        print(f"❌  No countries found in region '{region}'.", file=sys.stderr)
        return 1

    data.sort(key=lambda c: c.get("population", 0), reverse=True)
    print(f"\n  Countries in {region.title()} ({len(data)} total, sorted by population):\n")
    for c in data:
        name = c.get("name", {}).get("common", "?")
        pop  = format_population(c.get("population", 0))
        cap  = (c.get("capital") or ["N/A"])[0]
        flag = c.get("flag", "")
        print(f"  {flag}  {name:<35} pop: {pop:<10} capital: {cap}")
    print()
    return 0


# ── Entry point ───────────────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="country-explorer",
        description="Explore countries with live weather data. No API key required.",
    )
    sub = p.add_subparsers(dest="command", required=True)

    # info
    pi = sub.add_parser("info", help="Show details for a country")
    pi.add_argument("country", help="Country name (e.g. 'Japan', 'New Zealand')")
    pi.add_argument("--no-weather", action="store_true", help="Skip weather fetch")
    pi.add_argument("--first", action="store_true", help="Suppress disambiguation notice")
    pi.set_defaults(func=cmd_info)

    # compare
    pc = sub.add_parser("compare", help="Compare two or more countries")
    pc.add_argument("countries", nargs="+", metavar="COUNTRY",
                    help="Country names to compare")
    pc.add_argument("--no-weather", action="store_true", help="Skip weather fetch")
    pc.set_defaults(func=cmd_compare)

    # region
    pr = sub.add_parser("region", help="List countries in a region")
    pr.add_argument("region", help="Region name (e.g. 'europe', 'asia', 'africa')")
    pr.set_defaults(func=cmd_region)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    # Edge case handled (line 315-320): if the user provides no command at all
    # (just runs `python app.py`), argparse required=True raises a clean error
    # instead of an AttributeError from missing `args.func`.
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n⚠️  Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
