import unittest
from datetime import datetime, timedelta

from forecast import associations, forecast


class ForecastTests(unittest.TestCase):
    def setUp(self):
        self.points = [[(datetime(2020, 1, 1) + timedelta(hours=i)).isoformat(),
                        [i % 24, 50, 1000], None] for i in range(124)]

    def test_no_target_leakage(self):
        result = forecast(self.points)
        self.assertEqual((result["train"], result["count"]), (80, 20))
        self.assertEqual(len(result["future"]), 6)
        self.points[-1][1][0] = 999
        self.assertEqual(result["predicted"], forecast(self.points)["predicted"])

    def test_missing_hours(self):
        self.assertIsNone(forecast(self.points[:60]))
        self.points[-24][1] = None
        self.assertEqual(forecast(self.points)["future"], [])

    def test_constant_sensor_and_inverse_relationship(self):
        self.assertEqual(associations([("a", 0, 1, 2), ("b", 1, 0, 2)]), [-1, None, None])
