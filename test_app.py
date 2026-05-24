#!/usr/bin/env python3
"""
Test suite for country-weather-explorer.
Run:  python3 test_app.py
All dependencies are Python standard library — no pytest required.
"""

import contextlib
import io
import json
import socket
import sys
import unittest
from unittest.mock import MagicMock, call, patch

import urllib.error

sys.path.insert(0, ".")
import app


# ── Shared fixtures ───────────────────────────────────────────────────────────
def _mock_resp(data):
    """Return a context-manager mock that yields JSON-encoded data."""
    m = MagicMock()
    m.__enter__ = lambda s: s
    m.__exit__ = MagicMock(return_value=False)
    m.read.return_value = json.dumps(data).encode()
    return m


def _mock_resp_raw(raw: bytes):
    """Return a context-manager mock that yields raw bytes (non-JSON)."""
    m = MagicMock()
    m.__enter__ = lambda s: s
    m.__exit__ = MagicMock(return_value=False)
    m.read.return_value = raw
    return m


JAPAN = {
    "name": {"common": "Japan", "nativeName": {"jpn": {"common": "日本"}}},
    "capital": ["Tokyo"],
    "region": "Asia",
    "subregion": "Eastern Asia",
    "population": 125_681_593,
    "area": 377_930.0,
    "currencies": {"JPY": {"name": "Japanese yen"}},
    "languages": {"jpn": "Japanese"},
    "tld": [".jp"],
    "timezones": ["UTC+09:00"],
    "borders": ["KOR", "CHN", "RUS"],
    "flag": "🇯🇵",
    "latlng": [36.0, 138.0],
}
JAPAN_LIST = [JAPAN]

WEATHER_OK = {
    "current": {
        "temperature_2m": 22.1,
        "relative_humidity_2m": 65,
        "wind_speed_10m": 12.5,
        "weathercode": 1,           # "Mainly clear"
        "time": "2025-01-01T12:00",
    }
}

# Disputed / special territory with every optional field absent or None
SPARSE = {
    "name": {"common": "Nowhere", "nativeName": {}},
    "capital": None,        # None, not missing key
    "region": "Antarctic",
    "subregion": "",
    "population": 0,
    "area": None,           # triggers the 'N/A' branch in print_country
    "currencies": None,     # None, not {}
    "languages": None,      # None, not {}
    "tld": [],
    "timezones": [],
    "borders": [],
    "flag": "",
    "latlng": [],           # empty → weather fetch skipped
}
SPARSE_LIST = [SPARSE]

# Currency entry whose dict value is missing the 'name' key
BROKEN_CURRENCY = {
    "name": {"common": "Brokenland", "nativeName": {}},
    "capital": ["Breaktown"],
    "region": "Test",
    "subregion": "",
    "population": 1,
    "area": 1.0,
    "currencies": {"BRK": {}},   # no 'name' key inside value
    "languages": {"brk": "Brokish"},
    "tld": [".bk"],
    "timezones": ["UTC"],
    "borders": [],
    "flag": "",
    "latlng": [0.0, 0.0],
}


def _capture(fn, *a, **kw) -> str:
    """Call fn(*a, **kw) and return everything printed to stdout."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        fn(*a, **kw)
    return buf.getvalue()


def _info_args(**kw):
    a = MagicMock()
    a.country        = kw.get("country", "Japan")
    a.no_weather     = kw.get("no_weather", True)
    a.quiet          = kw.get("quiet", True)
    a.expand_borders = kw.get("expand_borders", False)
    return a


def _compare_args(countries, no_weather=True):
    a = MagicMock()
    a.countries  = countries
    a.no_weather = no_weather
    return a


# ═══════════════════════════════════════════════════════════════════════════════
# fetch_json
# ═══════════════════════════════════════════════════════════════════════════════
class TestFetchJson(unittest.TestCase):

    @patch("urllib.request.urlopen")
    def test_success_dict(self, mock_open):
        mock_open.return_value = _mock_resp({"ok": True})
        self.assertEqual(app.fetch_json("https://example.com"), {"ok": True})

    @patch("urllib.request.urlopen")
    def test_success_list(self, mock_open):
        mock_open.return_value = _mock_resp([1, 2, 3])
        self.assertEqual(app.fetch_json("https://example.com"), [1, 2, 3])

    @patch("urllib.request.urlopen")
    def test_404_no_retry(self, mock_open):
        """4xx errors must not be retried."""
        mock_open.side_effect = urllib.error.HTTPError(
            None, 404, "Not Found", None, None
        )
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=3)
        self.assertEqual(mock_open.call_count, 1)

    @patch("urllib.request.urlopen")
    def test_500_retries(self, mock_open):
        """5xx errors must be retried up to `retries` extra times."""
        mock_open.side_effect = urllib.error.HTTPError(
            None, 500, "Server Error", None, None
        )
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=2)
        self.assertEqual(mock_open.call_count, 3)   # 1 + 2 retries

    @patch("urllib.request.urlopen")
    def test_urlerror_retries(self, mock_open):
        """Network-level failure (URLError) must be retried."""
        mock_open.side_effect = urllib.error.URLError("Network unreachable")
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=1)
        self.assertEqual(mock_open.call_count, 2)

    @patch("urllib.request.urlopen")
    def test_socket_timeout_caught(self, mock_open):
        """
        socket.timeout is the actual exception urllib raises on timeout,
        distinct from the built-in TimeoutError below Python 3.11.
        It must be caught and converted to RuntimeError, not propagated raw.
        (app.py line 60)
        """
        mock_open.side_effect = socket.timeout("timed out")
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=0)
        self.assertEqual(mock_open.call_count, 1)

    @patch("urllib.request.urlopen")
    def test_builtin_timeout_caught(self, mock_open):
        """Built-in TimeoutError (used in test mocks) is also caught."""
        mock_open.side_effect = TimeoutError("timed out")
        with self.assertRaises(RuntimeError) as ctx:
            app.fetch_json("https://example.com", retries=1)
        self.assertIn("failed after", str(ctx.exception))
        self.assertEqual(mock_open.call_count, 2)

    @patch("urllib.request.urlopen")
    def test_malformed_json_is_runtime_error(self, mock_open):
        """
        If the API returns HTML (e.g. a CDN error page) json.loads raises
        JSONDecodeError.  We must convert that to RuntimeError so callers
        always see a uniform exception type.
        """
        mock_open.return_value = _mock_resp_raw(b"<html>Service Unavailable</html>")
        with self.assertRaises(RuntimeError) as ctx:
            app.fetch_json("https://example.com", retries=0)
        self.assertIn("Invalid JSON", str(ctx.exception))

    @patch("urllib.request.urlopen")
    def test_retry_error_message_includes_attempt_count(self, mock_open):
        mock_open.side_effect = socket.timeout("too slow")
        with self.assertRaises(RuntimeError) as ctx:
            app.fetch_json("https://example.com", retries=2)
        self.assertIn("3 attempt", str(ctx.exception))   # 1 + 2 retries = 3


# ═══════════════════════════════════════════════════════════════════════════════
# search_country
# ═══════════════════════════════════════════════════════════════════════════════
class TestSearchCountry(unittest.TestCase):

    @patch("app.fetch_json", return_value=JAPAN_LIST)
    def test_found(self, _):
        result = app.search_country("Japan")
        self.assertEqual(result[0]["name"]["common"], "Japan")

    @patch("app.fetch_json", side_effect=RuntimeError("404 Not Found"))
    def test_404_returns_empty_list(self, _):
        self.assertEqual(app.search_country("Narnia"), [])

    @patch("app.fetch_json", side_effect=RuntimeError("500 Server Error"))
    def test_5xx_propagates(self, _):
        with self.assertRaises(RuntimeError):
            app.search_country("Japan")

    def test_spaces_url_encoded(self):
        """
        Spaces in country names must be percent-encoded in the URL path.
        'New Zealand' → URL contains 'New%20Zealand', not 'New Zealand'.
        Without urllib.parse.quote the API returns 400 or ignores the query.
        (app.py line 85)
        """
        with patch("app.fetch_json", return_value=[]) as mf:
            app.search_country("New Zealand")
            url = mf.call_args[0][0]
        self.assertIn("New%20Zealand", url)
        self.assertNotIn(" ", url)

    def test_leading_trailing_whitespace_stripped(self):
        """Strip whitespace from user input before URL-encoding."""
        with patch("app.fetch_json", return_value=[]) as mf:
            app.search_country("  Japan  ")
            url = mf.call_args[0][0]
        self.assertTrue(url.endswith("/Japan"), msg=f"URL was: {url}")

    @patch("app.fetch_json", return_value={"not": "a list"})
    def test_non_list_response_returns_empty(self, _):
        """If the API returns a dict instead of a list, return [] safely."""
        self.assertEqual(app.search_country("X"), [])


# ═══════════════════════════════════════════════════════════════════════════════
# get_country_by_code
# ═══════════════════════════════════════════════════════════════════════════════
class TestGetCountryByCode(unittest.TestCase):

    @patch("app.fetch_json", return_value=JAPAN_LIST)
    def test_found(self, _):
        self.assertEqual(app.get_country_by_code("JP")["name"]["common"], "Japan")

    @patch("app.fetch_json", side_effect=RuntimeError("404"))
    def test_not_found_returns_none(self, _):
        self.assertIsNone(app.get_country_by_code("XX"))

    @patch("app.fetch_json", return_value=[])
    def test_empty_list_returns_none(self, _):
        self.assertIsNone(app.get_country_by_code("ZZ"))

    def test_code_is_uppercased_in_url(self):
        """ISO code must be uppercased; 'jp' → URL contains '/JP'."""
        with patch("app.fetch_json", return_value=JAPAN_LIST) as mf:
            app.get_country_by_code("jp")
            url = mf.call_args[0][0]
        self.assertIn("/JP", url)


# ═══════════════════════════════════════════════════════════════════════════════
# resolve_borders
# ═══════════════════════════════════════════════════════════════════════════════
class TestResolveBorders(unittest.TestCase):

    def test_empty_list_returns_none_string(self):
        self.assertEqual(app.resolve_borders([]), "None")

    @patch("app.get_country_by_code", return_value=None)
    def test_failed_lookup_falls_back_to_code(self, _):
        result = app.resolve_borders(["XXX"])
        self.assertIn("XXX", result)

    @patch("app.get_country_by_code", return_value=JAPAN)
    def test_successful_lookup_returns_name(self, _):
        result = app.resolve_borders(["JP"])
        self.assertIn("Japan", result)


# ═══════════════════════════════════════════════════════════════════════════════
# format_population
# ═══════════════════════════════════════════════════════════════════════════════
class TestFormatPopulation(unittest.TestCase):

    def test_billions(self): self.assertIn("B", app.format_population(1_400_000_000))
    def test_millions(self): self.assertIn("M", app.format_population(50_000_000))
    def test_thousands(self): self.assertIn("K", app.format_population(5_000))
    def test_hundreds(self): self.assertEqual("800", app.format_population(800))
    def test_zero(self):     self.assertEqual("0",   app.format_population(0))
    def test_exactly_1b(self): self.assertIn("B", app.format_population(1_000_000_000))
    def test_exactly_1m(self): self.assertIn("M", app.format_population(1_000_000))
    def test_exactly_1k(self): self.assertIn("K", app.format_population(1_000))


# ═══════════════════════════════════════════════════════════════════════════════
# get_weather
# ═══════════════════════════════════════════════════════════════════════════════
class TestGetWeather(unittest.TestCase):

    @patch("app.fetch_json", return_value=WEATHER_OK)
    def test_parses_all_fields(self, _):
        w = app.get_weather(36.0, 138.0)
        self.assertEqual(w["temp_c"],    22.1)
        self.assertEqual(w["humidity"],  65)
        self.assertEqual(w["wind_kmh"],  12.5)
        self.assertEqual(w["condition"], "Mainly clear")  # WMO code 1

    @patch("app.fetch_json", return_value=WEATHER_OK)
    def test_unknown_wmo_code_shown_as_unknown(self, mf):
        data = json.loads(json.dumps(WEATHER_OK))
        data["current"]["weathercode"] = 999
        mf.return_value = data
        w = app.get_weather(0.0, 0.0)
        self.assertIn("999", w["condition"])

    @patch("app.fetch_json", return_value={"current": {}})
    def test_empty_current_returns_none_fields_no_crash(self, _):
        """All fields must be None (not raise KeyError) for an empty current block."""
        w = app.get_weather(0.0, 0.0)
        self.assertIsNone(w["temp_c"])
        self.assertIsNone(w["humidity"])
        self.assertIsNone(w["wind_kmh"])

    @patch("app.fetch_json", return_value={})
    def test_missing_current_key_no_crash(self, _):
        """API response without 'current' key must not raise."""
        w = app.get_weather(0.0, 0.0)
        self.assertIsNone(w["temp_c"])


# ═══════════════════════════════════════════════════════════════════════════════
# print_country
# ═══════════════════════════════════════════════════════════════════════════════
class TestPrintCountry(unittest.TestCase):

    def test_full_country_no_crash(self):
        out = _capture(app.print_country, JAPAN)
        self.assertIn("Japan", out)
        self.assertIn("Tokyo", out)
        self.assertIn("125.68M", out)

    def test_none_area_shows_na(self):
        """area=None must show 'N/A', not raise TypeError on :,.0f format."""
        out = _capture(app.print_country, SPARSE)
        self.assertIn("N/A", out)

    def test_none_capital_shows_na(self):
        """capital=None must show 'N/A'."""
        out = _capture(app.print_country, SPARSE)
        self.assertIn("N/A", out)

    def test_none_currencies_no_crash(self):
        out = _capture(app.print_country, SPARSE)
        self.assertIn("N/A", out)

    def test_currency_missing_name_key_no_crash(self):
        """Currency entry lacking a 'name' key must not raise KeyError."""
        out = _capture(app.print_country, BROKEN_CURRENCY)
        self.assertIn("BRK", out)   # falls back to code

    def test_weather_section_shown_when_provided(self):
        w = {"condition": "Clear sky", "temp_c": 20,
             "humidity": 50, "wind_kmh": 10, "time": "12:00"}
        out = _capture(app.print_country, JAPAN, weather=w)
        self.assertIn("Weather in Tokyo", out)
        self.assertIn("Clear sky", out)

    def test_weather_section_absent_when_none(self):
        out = _capture(app.print_country, JAPAN, weather=None)
        self.assertNotIn("Weather", out)

    def test_empty_dict_does_not_crash(self):
        """Completely empty country dict must not crash."""
        out = _capture(app.print_country, {})
        self.assertIn("Unknown", out)

    def test_many_timezones_truncated_with_ellipsis(self):
        c = dict(JAPAN)
        c["timezones"] = ["UTC-12", "UTC-11", "UTC-10", "UTC-9", "UTC-8"]
        out = _capture(app.print_country, c)
        self.assertIn("…", out)


# ═══════════════════════════════════════════════════════════════════════════════
# print_comparison_table
# ═══════════════════════════════════════════════════════════════════════════════
class TestPrintComparisonTable(unittest.TestCase):

    def test_renders_without_crash(self):
        w = {"temp_c": 20, "humidity": 50, "wind_kmh": 10,
             "condition": "Clear sky", "time": "12:00"}
        out = _capture(app.print_comparison_table, [(JAPAN, w), (JAPAN, None)])
        self.assertIn("Japan", out)
        self.assertIn("Tokyo", out)

    def test_none_weather_shows_dash_not_none_string(self):
        """Weather=None must show '—', not the string 'None'."""
        out = _capture(app.print_comparison_table, [(JAPAN, None), (JAPAN, None)])
        self.assertNotIn("None", out)
        self.assertIn("—", out)

    def test_none_temp_shows_dash_not_none_string(self):
        """temp_c=None (partial weather response) must show '—', not 'None'."""
        partial = {"temp_c": None, "humidity": None,
                   "wind_kmh": None, "condition": "Clear", "time": ""}
        out = _capture(app.print_comparison_table,
                       [(JAPAN, partial), (JAPAN, partial)])
        self.assertNotIn("None", out)

    def test_none_area_shows_na(self):
        out = _capture(app.print_comparison_table,
                       [(SPARSE, None), (JAPAN, None)])
        self.assertIn("N/A", out)


# ═══════════════════════════════════════════════════════════════════════════════
# cmd_info
# ═══════════════════════════════════════════════════════════════════════════════
class TestCmdInfo(unittest.TestCase):

    @patch("app.get_weather", return_value={
        "temp_c": 20, "humidity": 50, "wind_kmh": 10,
        "condition": "Clear sky", "time": "12:00"})
    @patch("app.search_country", return_value=JAPAN_LIST)
    def test_happy_path_returns_0(self, _, __):
        self.assertEqual(app.cmd_info(_info_args(no_weather=False)), 0)

    @patch("app.search_country", return_value=[])
    def test_no_match_returns_1(self, _):
        self.assertEqual(app.cmd_info(_info_args(country="Narnia")), 1)

    @patch("app.get_weather", side_effect=RuntimeError("timeout"))
    @patch("app.search_country", return_value=JAPAN_LIST)
    def test_weather_failure_still_returns_0(self, _, __):
        """A weather API failure must not crash the info command."""
        self.assertEqual(app.cmd_info(_info_args(no_weather=False)), 0)

    @patch("app.search_country", return_value=SPARSE_LIST)
    def test_sparse_country_no_crash(self, _):
        """Country with None capital/area/latlng must render without error."""
        self.assertEqual(app.cmd_info(_info_args()), 0)

    @patch("app.search_country", return_value=[JAPAN, JAPAN])
    def test_exact_match_chosen_silently(self, _):
        """Exact case-insensitive name match suppresses disambiguation notice."""
        import io as _io
        err = _io.StringIO()
        with contextlib.redirect_stderr(err):
            rc = app.cmd_info(_info_args(country="Japan", quiet=False))
        self.assertEqual(rc, 0)
        self.assertNotIn("Multiple", err.getvalue())

    @patch("app.search_country", return_value=[JAPAN,
        {**JAPAN, "name": {"common": "Japan (Special)", "nativeName": {}}}])
    def test_ambiguous_match_notice_shown(self, _):
        """If no exact match, notice is printed to stderr (unless --quiet)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            app.cmd_info(_info_args(country="jap", quiet=False))
        self.assertIn("Multiple", err.getvalue())

    @patch("app.search_country", return_value=JAPAN_LIST)
    def test_no_weather_flag_skips_weather(self, _):
        """--no-weather must prevent any call to get_weather."""
        with patch("app.get_weather") as mock_w:
            app.cmd_info(_info_args(no_weather=True))
            mock_w.assert_not_called()


# ═══════════════════════════════════════════════════════════════════════════════
# cmd_compare
# ═══════════════════════════════════════════════════════════════════════════════
class TestCmdCompare(unittest.TestCase):

    @patch("app.search_country", return_value=JAPAN_LIST)
    def test_single_name_rejected(self, _):
        self.assertEqual(app.cmd_compare(_compare_args(["Japan"])), 1)

    @patch("app.search_country", return_value=[])
    def test_all_invalid_returns_1(self, _):
        self.assertEqual(app.cmd_compare(_compare_args(["Narnia", "Gondor"])), 1)

    @patch("app.search_country", side_effect=[JAPAN_LIST, []])
    def test_one_valid_one_invalid_returns_1(self, _):
        """Fewer than 2 valid countries → nothing to compare → exit 1."""
        self.assertEqual(app.cmd_compare(_compare_args(["Japan", "Narnia"])), 1)

    @patch("app.search_country", return_value=JAPAN_LIST)
    def test_two_valid_returns_0(self, _):
        self.assertEqual(app.cmd_compare(_compare_args(["Japan", "Germany"])), 0)

    @patch("app.get_weather", side_effect=RuntimeError("timeout"))
    @patch("app.search_country", return_value=JAPAN_LIST)
    def test_weather_failure_still_compares(self, _, __):
        """Weather failure on one country must not abort the compare."""
        rc = app.cmd_compare(_compare_args(["Japan", "Germany"], no_weather=False))
        self.assertEqual(rc, 0)


# ═══════════════════════════════════════════════════════════════════════════════
# cmd_region
# ═══════════════════════════════════════════════════════════════════════════════
class TestCmdRegion(unittest.TestCase):

    @patch("app.fetch_json", return_value=JAPAN_LIST)
    def test_happy_path(self, _):
        a = MagicMock(); a.region = "Asia"
        self.assertEqual(app.cmd_region(a), 0)

    @patch("app.fetch_json", side_effect=RuntimeError("500"))
    def test_api_error_returns_1(self, _):
        a = MagicMock(); a.region = "Asia"
        self.assertEqual(app.cmd_region(a), 1)

    @patch("app.fetch_json", return_value=[])
    def test_empty_result_returns_1(self, _):
        a = MagicMock(); a.region = "Atlantis"
        self.assertEqual(app.cmd_region(a), 1)

    @patch("app.fetch_json", return_value=JAPAN_LIST)
    def test_region_url_encoded(self, mf):
        """Region names are URL-encoded (handles multi-word names)."""
        a = MagicMock(); a.region = "South Asia"
        app.cmd_region(a)
        url = mf.call_args[0][0]
        self.assertIn("South%20Asia", url)

    @patch("app.fetch_json", return_value=[
        {**JAPAN, "population": 100},
        {**JAPAN, "name": {"common": "SmallLand", "nativeName": {}}, "population": 10},
    ])
    def test_sorted_by_population_descending(self, _):
        a = MagicMock(); a.region = "Asia"
        out = _capture(app.cmd_region, a)
        japan_pos = out.index("Japan")
        small_pos = out.index("SmallLand")
        self.assertLess(japan_pos, small_pos)


if __name__ == "__main__":
    unittest.main(verbosity=2)
