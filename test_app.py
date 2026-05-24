#!/usr/bin/env python3
"""
Tests for country-weather-explorer.
Run: python test_app.py
"""

import sys
import json
import unittest
from unittest.mock import patch, MagicMock
import urllib.error

# Add project root to path
sys.path.insert(0, ".")
import app


# ── Helpers ──────────────────────────────────────────────────────────────────
def make_mock_response(data: dict | list, status: int = 200):
    encoded = json.dumps(data).encode()
    m = MagicMock()
    m.__enter__ = lambda s: s
    m.__exit__  = MagicMock(return_value=False)
    m.read.return_value = encoded
    m.status = status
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


# ── fetch_json tests ──────────────────────────────────────────────────────────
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
        self.assertEqual(mock_open.call_count, 2)   # 1 attempt + 1 retry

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


# ── search_country tests ──────────────────────────────────────────────────────
class TestSearchCountry(unittest.TestCase):

    @patch("app.fetch_json", return_value=SAMPLE_COUNTRY)
    def test_found(self, _):
        result = app.search_country("Japan")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["name"]["common"], "Japan")

    @patch("app.fetch_json", side_effect=RuntimeError("HTTPError: 404 Not Found"))
    def test_not_found_returns_empty(self, _):
        result = app.search_country("Narnia")
        self.assertEqual(result, [])

    @patch("app.fetch_json", side_effect=RuntimeError("500 Server Error"))
    def test_server_error_propagates(self, _):
        with self.assertRaises(RuntimeError):
            app.search_country("Japan")

    def test_spaces_in_name_encoded(self):
        """Country names with spaces must be URL-encoded."""
        with patch("app.fetch_json", return_value=[]) as mock_fetch:
            app.search_country("New Zealand")
            called_url = mock_fetch.call_args[0][0]
            self.assertIn("New%20Zealand", called_url)
            self.assertNotIn(" ", called_url)


# ── get_weather tests ─────────────────────────────────────────────────────────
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


# ── format_population tests ───────────────────────────────────────────────────
class TestFormatPopulation(unittest.TestCase):

    def test_billions(self):
        self.assertIn("B", app.format_population(1_400_000_000))

    def test_millions(self):
        self.assertIn("M", app.format_population(50_000_000))

    def test_thousands(self):
        self.assertIn("K", app.format_population(5_000))

    def test_small(self):
        self.assertEqual("800", app.format_population(800))

    def test_zero(self):
        self.assertEqual("0", app.format_population(0))


# ── cmd_info tests ────────────────────────────────────────────────────────────
class TestCmdInfo(unittest.TestCase):

    @patch("app.get_weather", return_value={"temp_c": 20, "humidity": 50,
                                            "wind_kmh": 10, "condition": "Clear sky",
                                            "time": "12:00"})
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_info_happy_path(self, _, __, capsys=None):
        args = MagicMock()
        args.country = "Japan"
        args.no_weather = False
        args.first = True
        rc = app.cmd_info(args)
        self.assertEqual(rc, 0)

    @patch("app.search_country", return_value=[])
    def test_info_no_match(self, _):
        args = MagicMock()
        args.country = "Narnia"
        args.no_weather = True
        args.first = True
        rc = app.cmd_info(args)
        self.assertEqual(rc, 1)

    @patch("app.get_weather", side_effect=RuntimeError("timeout"))
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_info_weather_failure_graceful(self, _, __):
        """Weather failure must not crash the info command."""
        args = MagicMock()
        args.country = "Japan"
        args.no_weather = False
        args.first = True
        rc = app.cmd_info(args)
        self.assertEqual(rc, 0)


# ── cmd_compare tests ─────────────────────────────────────────────────────────
class TestCmdCompare(unittest.TestCase):

    @patch("app.get_weather", return_value={"temp_c": 20, "humidity": 50,
                                            "wind_kmh": 10, "condition": "Clear",
                                            "time": "12:00"})
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_compare_needs_two(self, _, __):
        args = MagicMock()
        args.countries = ["Japan"]
        args.no_weather = True
        rc = app.cmd_compare(args)
        self.assertEqual(rc, 1)

    @patch("app.get_weather", return_value={"temp_c": 20, "humidity": 50,
                                            "wind_kmh": 10, "condition": "Clear",
                                            "time": "12:00"})
    @patch("app.search_country", return_value=SAMPLE_COUNTRY)
    def test_compare_two_countries(self, _, __):
        args = MagicMock()
        args.countries = ["Japan", "Germany"]
        args.no_weather = False
        rc = app.cmd_compare(args)
        self.assertEqual(rc, 0)

    @patch("app.search_country", return_value=[])
    def test_compare_all_invalid(self, _):
        args = MagicMock()
        args.countries = ["Narnia", "Gondor"]
        args.no_weather = True
        rc = app.cmd_compare(args)
        self.assertEqual(rc, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
