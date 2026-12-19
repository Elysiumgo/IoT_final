import unittest

from dashboard import app, hourly, select


class DashboardTests(unittest.TestCase):
    def test_hourly_forecast_uses_previous_day_only(self):
        points = hourly([
            ("2014-02-13T00:00:00", 0, 60, 990),
            ("2014-02-13T00:20:00", 4, 80, 1000),
            ("2014-02-14T00:00:00", 15, 90, 998),
        ])
        self.assertIsNone(points[0][2])
        self.assertIsNone(points[1][1])
        self.assertEqual(points[2][2], [2, 70, 995])

    def test_dates_include_last_day(self):
        rows = [("2014-02-13T23:59:00",), ("2014-02-14T00:00:00",)]
        self.assertEqual(select(rows, {"end": "2014-02-13"}), rows[:1])
        response = app.test_client().get("/api/analysis?start=2014-02-14&end=2014-02-13")
        self.assertEqual(response.status_code, 400)

    def test_web_control_rejects_invalid_settings(self):
        client = app.test_client()
        for fields in ({"topic": "#"}, {"rate": "nan"}, {"port": 0}, {"limit": -1}):
            response = client.post("/api/pub/start", headers={"X-Console": "1"},
                                   json={"host": "localhost", **fields})
            self.assertEqual(response.status_code, 400)

    def test_empty_period(self):
        result = app.test_client().get("/api/analysis?start=2020-01-01").json
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["points"], [])
