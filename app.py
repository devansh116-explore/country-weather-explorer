#!/usr/bin/env python3
"""
Country Weather Explorer
Combines REST Countries API + Open-Meteo (free, no key needed)
to give rich, comparative country + weather data.
"""

import sys
import json
import socket
import time
import argparse
import urllib.request
import urllib.error
import urllib.parse
from typing import Optional, Union

# ── Constants ────────────────────────────────────────────────────────────────
COUNTRIES_API = "https://restcountries.com/v3.1"
WEATHER_API   = "https://api.open-meteo.com/v1/forecast"
TIMEOUT       = 10   # seconds
MAX_RETRIES   = 2


# ── HTTP helpers ─────────────────────────────────────────────────────────────
def fetch_json(url: str, retries: int = MAX_RETRIES) -> Union[dict, list]:
    """
    Fetch and return parsed JSON from url with retry + timeout handling.

    Retries on 5xx and network failures up to `retries` times with linear
    back-off. Fails immediately on 4xx (caller's fault, not transient).

    Edge cases handled:
    - socket.timeout: what urllib actually raises when the timeout fires
      (NOT built-in TimeoutError; they are distinct types below Python 3.11).
    - json.JSONDecodeError: CDN error pages return HTML, not JSON; we convert
      this to a clean RuntimeError instead of letting the raw exception escape.
    - Broad except Exception is intentionally avoided so KeyboardInterrupt
      and SystemExit propagate to the caller unimpeded.
    """
    attempt = 0
    last_error = None
    while attempt <= retries:
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "country-weather-explorer/1.0",
                },
            )
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                raw = resp.read().decode()
                try:
                    return json.loads(raw)
                except json.JSONDecodeError as e:
                    raise RuntimeError(f"Invalid JSON from API: {e}") from e

        except urllib.error.HTTPError as e:
            last_error = e
            if e.code < 500:        # 4xx → caller error, don't retry
                break
        except urllib.error.URLError as e:
            last_error = e          # network-level failure → retry
        except (socket.timeout, TimeoutError) as e:
            # socket.timeout is what urllib raises on timeout;
            # TimeoutError is kept for test-mock compatibility.
            last_error = e

        attempt += 1
        if attempt <= retries:
            time.sleep(1.5 * attempt)   # linear back-off

    raise RuntimeError(
        f"API request failed after {attempt} attempt(s): {last_error}"
    )


# ── Country helpers ───────────────────────────────────────────────────────────
def search_country(query: str) -> list:
    """
    Search REST Countries by name; return a list of matching country dicts.

    Returns [] if the API responds with 404 (no match).
    Raises RuntimeError on 5xx or network failure.

    Edge case: spaces in multi-word names (e.g. 'New Zealand') must be
    percent-encoded before insertion into the URL path (line 85). Without
    urllib.parse.quote the URL contains a literal space, which is invalid
    per RFC 3986 and causes the API to return 400 or an empty result.
    """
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
    """
    Fetch a single country by ISO alpha-2/3 code (e.g. 'KOR', 'DE').

    Returns None on any failure so callers can fall back gracefully.
    Used internally by resolve_borders to turn codes into full names.
    """
    url = f"{COUNTRIES_API}/alpha/{code.strip().upper()}"
    try:
        data = fetch_json(url)
        return data[0] if isinstance(data, list) and data else None
    except RuntimeError:
        return None


def resolve_borders(border_codes: list) -> str:
    """
    Convert a list of ISO border codes into a comma-separated string of
    full country names, falling back to the raw code on any API failure.

    Example: ['KOR', 'CHN'] → 'South Korea, China'
    """
    if not border_codes:
        return "None"
    names = []
    for code in border_codes:
        country = get_country_by_code(code)
        if country:
            names.append(country.get("name", {}).get("common", code))
        else:
            names.append(code)      # graceful fallback: keep raw ISO code
    return ", ".join(names)


def format_population(n: int) -> str:
    """Format an integer population as a human-readable string (e.g. '1.40B')."""
    if n >= 1_000_000_000:
        return f"{n / 1_000_000_000:.2f}B"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.2f}M"
    if n >= 1_000:
        return f"{n / 1_000:.1f}K"
    return str(n)


# ── Weather helpers ───────────────────────────────────────────────────────────
WMO_CODES = {
    0: "Clear sky",        1: "Mainly clear",      2: "Partly cloudy",    3: "Overcast",
    45: "Foggy",           48: "Icy fog",
    51: "Light drizzle",   53: "Drizzle",           55: "Heavy drizzle",
    61: "Slight rain",     63: "Rain",              65: "Heavy rain",
    71: "Slight snow",     73: "Snow",              75: "Heavy snow",      77: "Snow grains",
    80: "Slight showers",  81: "Showers",           82: "Violent showers",
    85: "Snow showers",    86: "Heavy snow showers",
    95: "Thunderstorm",    96: "Thunderstorm+hail", 99: "Thunderstorm+heavy hail",
}


def get_weather(lat: float, lon: float) -> dict:
    """
    Fetch current weather from Open-Meteo for the given coordinates.

    Returns a dict with keys: temp_c, humidity, wind_kmh, condition, time.
    Any field may be None if the API omits it (handled gracefully by callers).
    """
    params = urllib.parse.urlencode({
        "latitude":        lat,
        "longitude":       lon,
        "current":         "temperature_2m,relative_humidity_2m,wind_speed_10m,weathercode",
        "wind_speed_unit": "kmh",
        "timezone":        "auto",
    })
    data = fetch_json(f"{WEATHER_API}?{params}")
    cur  = data.get("current", {})
    code = cur.get("weathercode", -1)
    return {
        "temp_c":    cur.get("temperature_2m"),
        "humidity":  cur.get("relative_humidity_2m"),
        "wind_kmh":  cur.get("wind_speed_10m"),
        "condition": WMO_CODES.get(code, f"Unknown (code {code})"),
        "time":      cur.get("time", ""),
    }


# ── Display helpers ───────────────────────────────────────────────────────────
def divider(char: str = "─", width: int = 60) -> str:
    """Return a horizontal rule string of the given character and width."""
    return char * width


def print_country(c: dict, weather: Optional[dict] = None,
                  expand_borders: bool = False) -> None:
    """
    Print a formatted country information card to stdout.

    Handles all known cases where REST Countries fields may be None or missing:
    - capital: None for some disputed/special territories → shown as 'N/A'
    - area: None for some territories → shown as 'N/A' (avoids TypeError on
      the :,.0f format spec which cannot accept None)
    - currencies / languages: None rather than {} for some territories
    - latlng: empty list for stateless entities → no weather section rendered
    """
    name       = c.get("name", {}).get("common", "Unknown")
    native     = list(c.get("name", {}).get("nativeName", {}).values())
    native_str = native[0].get("common", "") if native else ""

    capital    = (c.get("capital") or ["N/A"])[0]
    region     = c.get("region", "N/A")
    subregion  = c.get("subregion") or ""
    pop        = c.get("population") or 0
    area       = c.get("area")                  # intentionally None-able
    currencies = c.get("currencies") or {}
    langs      = c.get("languages") or {}
    tlds       = c.get("tld") or []
    borders    = c.get("borders") or []
    timezones  = c.get("timezones") or []
    flag       = c.get("flag", "")

    # Guard against currencies entries that lack a 'name' key
    cur_parts = []
    for code, val in currencies.items():
        cur_name = val.get("name", code) if isinstance(val, dict) else code
        cur_parts.append(f"{cur_name} ({code})")
    cur_list  = ", ".join(cur_parts) or "N/A"
    lang_list = ", ".join(langs.values()) or "N/A"

    if expand_borders and borders:
        border_str = resolve_borders(borders)
    else:
        border_str = ", ".join(borders) if borders else "None"

    print()
    print(divider("═"))
    print(f"  {flag}  {name}  ({native_str})")
    print(divider("═"))
    print(f"  Capital     : {capital}")
    print(f"  Region      : {region}" + (f" / {subregion}" if subregion else ""))
    print(f"  Population  : {format_population(pop)}")
    print(f"  Area        : {area:,.0f} km²" if area is not None else "  Area        : N/A")
    print(f"  Currency    : {cur_list}")
    print(f"  Languages   : {lang_list}")
    print(f"  TLD         : {', '.join(tlds) or 'N/A'}")
    tz_str = ", ".join(timezones[:3]) + (" …" if len(timezones) > 3 else "")
    print(f"  Timezones   : {tz_str or 'N/A'}")
    print(f"  Borders     : {border_str}")

    if weather:
        print()
        print(f"  ── Weather in {capital} ──")
        print(f"  Condition   : {weather['condition']}")
        print(f"  Temperature : {weather['temp_c']} °C")
        print(f"  Humidity    : {weather['humidity']} %")
        print(f"  Wind        : {weather['wind_kmh']} km/h")
        print(f"  As of       : {weather['time']}")

    print(divider("─"))


def print_comparison_table(countries: list) -> None:
    """
    Print a Unicode box-drawing comparison table for a list of
    (country_dict, weather_dict_or_None) tuples.

    Handles None weather gracefully (shows '—') and None area (shows 'N/A').
    Weather fields that are None (e.g. temp_c=None from a partial API response)
    are displayed as '—' rather than the string 'None'.
    """
    headers = ["Field", *[c.get("name", {}).get("common", "?")[:15] for c, _ in countries]]

    def safe_weather(w: Optional[dict], key: str, width: int = 0) -> str:
        """Return a display-safe weather value, never the string 'None'."""
        if not w:
            return "—"
        val = w.get(key)
        if val is None:
            return "—"
        s = str(val)
        return s[:width] if width else s

    rows = []
    for label, fn in [
        ("Capital",    lambda c, _: (c.get("capital") or ["N/A"])[0]),
        ("Population", lambda c, _: format_population(c.get("population") or 0)),
        ("Area km²",   lambda c, _: f"{c['area']:,.0f}" if c.get("area") is not None else "N/A"),
        ("Region",     lambda c, _: c.get("region", "N/A")),
        ("Temp °C",    lambda c, w: safe_weather(w, "temp_c")),
        ("Condition",  lambda c, w: safe_weather(w, "condition", 18)),
        ("Wind km/h",  lambda c, w: safe_weather(w, "wind_kmh")),
    ]:
        rows.append([label, *[fn(c, w) for c, w in countries]])

    col_w = [max(len(str(r[i])) for r in [headers] + rows) + 2
             for i in range(len(headers))]

    def fmt_row(r: list) -> str:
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
    """
    Show a full information card for a single country, with live weather.

    Disambiguation: if the search returns multiple matches (e.g. 'guinea'
    matches Guinea, Guinea-Bissau, Equatorial Guinea, Papua New Guinea) we
    first try an exact case-insensitive name match. If that succeeds we use
    it silently. If not, we print a notice listing the matches and use the
    first result, unless --quiet suppresses the notice.
    """
    results = search_country(args.country)
    if not results:
        print(f"❌  No country found matching '{args.country}'.", file=sys.stderr)
        return 1

    if len(results) > 1:
        exact = [r for r in results
                 if r.get("name", {}).get("common", "").lower() == args.country.lower()]
        if exact:
            results = exact
        elif not args.quiet:
            names = [r.get("name", {}).get("common", "?") for r in results]
            print(f"ℹ️  Multiple matches: {', '.join(names)}", file=sys.stderr)
            print("   Showing first result. Use a more specific name to select another.",
                  file=sys.stderr)

    c       = results[0]
    weather = None
    if not args.no_weather:
        latlng = c.get("latlng") or []
        if len(latlng) == 2:
            try:
                weather = get_weather(latlng[0], latlng[1])
            except RuntimeError as e:
                print(f"⚠️  Could not fetch weather: {e}", file=sys.stderr)

    print_country(c, weather, expand_borders=args.expand_borders)
    return 0


def cmd_compare(args) -> int:
    """
    Print a side-by-side comparison table for two or more countries.

    Skips countries that cannot be found; exits with code 1 if fewer than
    two valid countries remain (nothing meaningful to compare).
    """
    if len(args.countries) < 2:
        print("❌  Please provide at least two country names to compare.", file=sys.stderr)
        return 1

    gathered = []
    for name in args.countries:
        results = search_country(name)
        if not results:
            print(f"⚠️  No country found for '{name}', skipping.", file=sys.stderr)
            continue
        c       = results[0]
        weather = None
        if not args.no_weather:
            latlng = c.get("latlng") or []
            if len(latlng) == 2:
                try:
                    weather = get_weather(latlng[0], latlng[1])
                except RuntimeError as e:
                    print(f"⚠️  Weather unavailable for '{name}': {e}", file=sys.stderr)
        gathered.append((c, weather))

    if len(gathered) < 2:
        msg = ("❌  No valid countries found."
               if not gathered else
               "⚠️  Only one valid country found — nothing to compare.")
        print(msg, file=sys.stderr)
        return 1

    print_comparison_table(gathered)
    return 0


def cmd_region(args) -> int:
    """
    List every country in a region, sorted by population (descending).

    Valid region names: Africa, Americas, Antarctic, Asia, Europe, Oceania.
    """
    region = args.region.strip()
    url    = f"{COUNTRIES_API}/region/{urllib.parse.quote(region)}"
    try:
        data = fetch_json(url)
    except RuntimeError as e:
        print(f"❌  Could not fetch region '{region}': {e}", file=sys.stderr)
        return 1

    if not data:
        print(f"❌  No countries found in region '{region}'.", file=sys.stderr)
        return 1

    data.sort(key=lambda c: c.get("population") or 0, reverse=True)
    print(f"\n  Countries in {region.title()} ({len(data)} total, by population):\n")
    for c in data:
        name = c.get("name", {}).get("common", "?")
        pop  = format_population(c.get("population") or 0)
        cap  = (c.get("capital") or ["N/A"])[0]
        flag = c.get("flag", "")
        print(f"  {flag}  {name:<35} pop: {pop:<10} capital: {cap}")
    print()
    return 0


# ── Entry point ───────────────────────────────────────────────────────────────
def build_parser() -> argparse.ArgumentParser:
    """Construct and return the top-level argument parser."""
    p = argparse.ArgumentParser(
        prog="country-explorer",
        description="Explore countries with live weather. No API key required.",
        epilog="APIs: restcountries.com (facts) + open-meteo.com (weather, no key)",
    )
    sub = p.add_subparsers(dest="command", required=True)

    # ── info ──
    pi = sub.add_parser("info", help="Show details for one country")
    pi.add_argument("country",
                    help="Country name, e.g. 'Japan' or 'New Zealand'")
    pi.add_argument("--no-weather", action="store_true",
                    help="Skip the Open-Meteo weather fetch")
    pi.add_argument("--expand-borders", action="store_true",
                    help="Resolve border ISO codes to full names (extra API calls)")
    pi.add_argument("--quiet", action="store_true",
                    help="Suppress disambiguation notices on stderr")
    pi.set_defaults(func=cmd_info)

    # ── compare ──
    pc = sub.add_parser("compare", help="Side-by-side table for two or more countries")
    pc.add_argument("countries", nargs="+", metavar="COUNTRY",
                    help="Two or more country names")
    pc.add_argument("--no-weather", action="store_true",
                    help="Skip weather fetches")
    pc.set_defaults(func=cmd_compare)

    # ── region ──
    pr = sub.add_parser("region",
                        help="List all countries in a region by population")
    pr.add_argument("region",
                    help="Region name: Africa, Americas, Asia, Europe, Oceania, Antarctic")
    pr.set_defaults(func=cmd_region)

    return p


def main() -> int:
    """Parse arguments and dispatch to the appropriate sub-command."""
    parser = build_parser()
    args   = parser.parse_args()
    try:
        return args.func(args)
    except KeyboardInterrupt:
        print("\n⚠️  Interrupted.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
