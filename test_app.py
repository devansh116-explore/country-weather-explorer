#!/usr/bin/env python3
"""
Tests for country-weather-explorer.
Run: python3 test_app.py
"""

import sys
import json
import socket
import unittest
from unittest.mock import patch, MagicMock
import urllib.error

sys.path.insert(0, ".")
import app


# ── Helpers ──────────────────────────────────────────────────────────────────
def make_mock_response(data):
    encoded = json.dumps(data).encode()
    m = MagicMock()
    m.__enter__ = lambda s: s
    m.__exit__  = MagicMock(return_value=False)
    m.read.return_value = encoded
    return m


SAMPLE_COUNTRY = [{
    "name": {"common": "Japan", "nativeName": {"jpn": {"common": "日本"}}},
    "capital": ["Tokyo"],
    "region": "Asia",
    "subregion": "Eastern Asia",
    "population": 125681593,
    "area": 377930.0,
    "currencies": {"JPY": {"name": "Japanese yen"}},
    "languages": {"jpn": "Japanese"},
    "tld": [".jp"],
    "timezones": ["UTC+09:00"],
    "borders": ["KOR", "CHN", "RUS"],
    "flag": "🇯🇵",
    "latlng": [36.0, 138.0],
}]

SAMPLE_WEATHER = {
    "current": {
        "temperature_2m": 22.1,
        "relative_humidity_2m": 65,
        "wind_speed_10m": 12.5,
        "weathercode": 1,
        "time": "2025-01-01T12:00",
    }
}

# Country with intentionally missing/None fields (disputed territory style)
SPARSE_COUNTRY = [{
    "name": {"common": "Nowhere", "nativeName": {}},
    "capital": None,
    "region": "Antarctic",
    "subregion": "",
    "population": 0,
    "area": None,          # no area data
    "currencies": None,
    "languages": None,
    "tld": [],
    "timezones": [],
    "borders": [],
    "flag": "",
    "latlng": [],          # no coordinates → no weather fetch
}]


# ── fetch_json ────────────────────────────────────────────────────────────────
class TestFetchJson(unittest.TestCase):

    @patch("urllib.request.urlopen")
    def test_success(self, mock_open):
        mock_open.return_value = make_mock_response({"ok": True})
        result = app.fetch_json("https://example.com")
        self.assertEqual(result, {"ok": True})

    @patch("urllib.request.urlopen")
    def test_timeout_retries_then_raises(self, mock_open):
        mock_open.side_effect = TimeoutError("timed out")
        with self.assertRaises(RuntimeError) as ctx:
            app.fetch_json("https://example.com", retries=1)
        self.assertIn("failed after", str(ctx.exception))
        self.assertEqual(mock_open.call_count, 2)

    @patch("urllib.request.urlopen")
    def test_socket_timeout_is_caught(self, mock_open):
        """socket.timeout is the real exception urllib raises on timeout."""
        mock_open.side_effect = socket.timeout("timed out")
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=0)
        self.assertEqual(mock_open.call_count, 1)

    @patch("urllib.request.urlopen")
    def test_http_404_no_retry(self, mock_open):
        mock_open.side_effect = urllib.error.HTTPError(
            url=None, code=404, msg="Not Found", hdrs=None, fp=None
        )
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=2)
        self.assertEqual(mock_open.call_count, 1)   # must not retry 4xx

    @patch("urllib.request.urlopen")
    def test_http_500_retries(self, mock_open):
        mock_open.side_effect = urllib.error.HTTPError(
            url=None, code=500, msg="Server Error", hdrs=None, fp=None
        )
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=1)
        self.assertEqual(mock_open.call_count, 2)   # retries on 5xx

    @patch("urllib.request.urlopen")
    def test_network_error(self, mock_open):
        mock_open.side_effect = urllib.error.URLError("Network unreachable")
        with self.assertRaises(RuntimeError):
            app.fetch_json("https://example.com", retries=0)

    @patch("urllib.request.urlopen")
    def test_malformed_json_raises_runtime_error(self, mock_open):
        """A CDN error page returning HTML must not crash with JSONDecodeError."""
        m = MagicMock()
        m.__enter__ = lambda s: s
        m.__exit__  = MagicMock(return_value=False)
        m.read.return_value = b"<html>error</html>"
        mock_open.return_value = m
        with self.assertRaises(RuntimeError) as ctx:
            app.fetch_json("https://example.com", retries=0)
        self.assertIn("Invalid JSON", str(ctx.exception))


# ── search_country ────────────────────────────────────────────────────────────
class TestSearchCountry(unittest.TestCase):

    @patch("app.fetch_json", return_value=SAMPLE_COUNTRY)
    def test_found(self, _):
        result = app.search_country("Japan")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"]["common"], "Japan")

    @patch("app.fetch_json", side_effect=RuntimeError("HTTPError: 404 Not Found"))
    def test_not_found_returns_empty(self, _):
        self.assertEqual(app.search_country("Narnia"), [])

    @patch("app.fetch_json", side_effect=RuntimeError("500 Server Error"))
    def test_server_error_propagates(self, _):
        with self.assertRaises(RuntimeError):
            app.search_country("Japan")

    def test_spaces_in_name_encoded(self):
        """Country names with spaces must be URL-encoded (line 68 in app.py)."""
        with patch("app.fetch_json", return_value=[]) as mock_fetch:
            app.search_country("New Zealand")
            called_url = mock_fetch.call_args[0][0]
            self.assertIn("New%20Zealand", called_url)
            self.assertNotIn(" ", called_url)

    def test_empty_query_stripped(self):
        """Leading/trailing whitespace must be stripped before encoding."""
        with patch("app.fetch_json", return_value=[]) as mock_fetch:
            app.search_country("  Japan  ")
            called_url = mock_fetch.call_args[0][0]
            self.assertTrue(called_url.endswith("/Japan"))


# ── get_country_by_code ───────────────────────────────────────────────────────
class TestGetCountryByCode(unittest.TestCase):

    @patch("app.fetch_json", return_value=SAMPLE_COUNTRY)
    def test_found_by_code(self, _):
        result = app.get_country_by_code("JP")
        self.assertEqual(result["name"]["common"], "Japan")

    @patch("app.fetch_json", side_effect=RuntimeError("404"))
    def test_not_found_returns_none(self, _):
        self.assertIsNone(app.get_country_by_code("XX"))

    @patch("app.fetch_json", return_value=[])
    def test_empty_list_returns_none(self, _):
        self.assertIsNone(app.get_country_by_code("ZZ"))

    def test_code_uppercased(self):
        """Code must be uppercased before the API call."""
        with patch("app.fetch_json", return_value=SAMPLE_COUNTRY) as mock_fetch:
            app.get_country_by_code("jp")
            called_url = mock_fetch.call_args[0][0]
            self.assertIn("/JP", called_url)


# ── get_weather ───────────────────────────────────────────────────────────────
class TestGetWeather(unittest.TestCase):

    @patch("app.fetch_json", return_value=SAMPLE_WEATHER)
    def test_parse_weather(self, _):
        w = app.get_weather(36.0, 138.0)
        self.assertEqual(w["temp_c"], 22.1)
        self.assertEqual(w["humidity"], 65)
        self.assertEqual(w["condition"], "Mainly clear")

    @patch("app.fetch_json", return_value=SAMPLE_WEATHER)
    def test_unknown_wmo_code(self, mock_fetch):
        bad = json.loads(json.dumps(SAMPLE_WEATHER))
        bad["current"]["weathercode"] = 999
        mock_fetch.return_value = bad
        w = app.get_weather(0.0, 0.0)
        self.assertIn("999", w["condition"])

    @patch("app.fetch_json", return_value={"current": {}})
    def test_missing_fields_return_none_not_crash(self, _):
        """An empty current block must not raise a KeyError."""
        w = app.get_weather(0.0, 0.0)
        self.assertIsNone(w["temp_c"])
        self.assertIsNone(w["humidity"])


# ── format_population ─────────────────────────────────────────────────────────
class TestFormatPopulation(unittest.TestCase):

    def test_billions(self):    self.assertIn("B", app.format_population(1_400_000_000))
    def test_millions(self):    self.assertIn("M", app.format_population(50_000_000))
    def test_thousands(self):   self.assertIn("K", app.format_population(5_000))
    def test_small(self):       self.assertEqual("800", app.format_population(800))
    def test_zero(self):        self.assertEqual("0", app.format_population(0))


# ── print_country ─────────────────────────────────────────────────────────────
class TestPrintCountry(unittest.TestCase):

    def test_none_area_does_not_crash(self):
        """area=None must print 'N/A', not raise TypeError on the format spec."""
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            app.print_country(SPARSE_COUNTRY[0])
        self.assertIn("N/A", buf.getvalue())

    def test_none_capital_does_not_crash(self):
        """capital=None must fall back to 'N/A'."""
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            app.print_country(SPARSE_COUNTRY[0])
        output = buf.getvalue()
        self.assertIn("N/A", output)

    def test_weather_section_shown(self):
        import io, contextlib
        w = {"condition": "Clear sky", "temp_c": 20,
             "humidity": 50, "wind_kmh": 10, "time": "12:00"}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            app.print_country(SAMPLE_COUNTRY[0], weather=w)
        self.assertIn("Weather in Tokyo", buf.getvalue())

    def test_no_weather_section_when_none(self):
        import io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            app.print_country(SAMPLE_COUNTRY[0], weather=None)
        self.assertNotIn("Weather", buf.getvalue())


# ── cmd_info ──────────────────────────────────────────────────────────────────
class TestCmdInfo(unittest.TestCase):

    def _args(self, country="Japan", no_weather=False, quiet=True,
              expand_borders=False):
        a = MagicMock()
        a.country        = country
        a.no_weather     = no_weather
        a.quiet          = quiet
        a.expand_borders = expand_borders
        return a

    @patch("app.get_weather", return_value={"temp_c": 20, "humidity": 50,
                                            "wind_kmh": 10, "condition": "Clear sky",
                                            "time": "12:00"})
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_happy_path(self, _, __):
        self.assertEqual(app.cmd_info(self._args()), 0)

    @patch("app.search_country", return_value=[])
    def test_no_match_returns_1(self, _):
        self.assertEqual(app.cmd_info(self._args("Narnia", no_weather=True)), 1)

    @patch("app.get_weather", side_effect=RuntimeError("timeout"))
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_weather_failure_still_returns_0(self, _, __):
        """Weather failure must not crash cmd_info."""
        self.assertEqual(app.cmd_info(self._args()), 0)

    @patch("app.search_country", return_value=SPARSE_COUNTRY)
    def test_sparse_country_no_crash(self, _):
        """Country with None area/capital/latlng must not crash."""
        self.assertEqual(app.cmd_info(self._args(no_weather=True)), 0)


# ── cmd_compare ───────────────────────────────────────────────────────────────
class TestCmdCompare(unittest.TestCase):

    def _args(self, countries, no_weather=True):
        a = MagicMock()
        a.countries  = countries
        a.no_weather = no_weather
        return a

    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_one_country_rejected(self, _):
        self.assertEqual(app.cmd_compare(self._args(["Japan"])), 1)

    @patch("app.get_weather", return_value={"temp_c": 20, "humidity": 50,
                                            "wind_kmh": 10, "condition": "Clear",
                                            "time": "12:00"})
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_two_countries_ok(self, _, __):
        self.assertEqual(app.cmd_compare(self._args(["Japan", "Germany"],
                                                    no_weather=False)), 0)

    @patch("app.search_country", return_value=[])
    def test_all_invalid_returns_1(self, _):
        self.assertEqual(app.cmd_compare(self._args(["Narnia", "Gondor"])), 1)

    @patch("app.search_country", side_effect=[SAMPLE_COUNTRY, []])
    def test_one_valid_one_invalid_returns_1(self, _):
        """Only one valid country found → nothing to compare → exit 1."""
        self.assertEqual(app.cmd_compare(self._args(["Japan", "Narnia"])), 1)


# ── cmd_region ────────────────────────────────────────────────────────────────
class TestCmdRegion(unittest.TestCase):

    @patch("app.fetch_json", return_value=SAMPLE_COUNTRY)
    def test_happy_path(self, _):
        a = MagicMock(); a.region = "Asia"
        self.assertEqual(app.cmd_region(a), 0)

    @patch("app.fetch_json", side_effect=RuntimeError("500"))
    def test_api_error_returns_1(self, _):
        a = MagicMock(); a.region = "Asia"
        self.assertEqual(app.cmd_region(a), 1)

    @patch("app.fetch_json", return_value=[])
    def test_empty_region_returns_1(self, _):
        a = MagicMock(); a.region = "Atlantis"
        self.assertEqual(app.cmd_region(a), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
