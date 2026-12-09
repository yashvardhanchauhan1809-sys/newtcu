import unittest

from medsupply.forecast import Forecast, fit_holt


class FitTests(unittest.TestCase):
    def test_constant_series_is_forecast_exactly(self) -> None:
        forecast = fit_holt([2.0] * 10)
        self.assertAlmostEqual(forecast.rate, 2.0)
        self.assertAlmostEqual(forecast.trend, 0.0)
        self.assertAlmostEqual(forecast.residual_sd, 0.0)

    def test_rising_series_projects_above_last_value_but_is_damped(self) -> None:
        forecast = fit_holt([1, 2, 3, 4, 5, 6, 7, 8])
        self.assertGreater(forecast.rate, 8.0)
        self.assertLess(forecast.rate, 10.0)

    def test_needs_two_observations(self) -> None:
        with self.assertRaises(ValueError):
            fit_holt([1.0])

    def test_noisy_series_reports_error_spread(self) -> None:
        self.assertGreater(fit_holt([1.0, 3.0, 1.0, 3.0, 1.0, 3.0]).residual_sd, 0.5)

    def test_zero_demand_never_depletes_stock(self) -> None:
        forecast = fit_holt([0.0] * 10)
        self.assertEqual(forecast.rate, 0.0)
        self.assertIsNone(forecast.days_until_depleted(10))


class ForecastTests(unittest.TestCase):
    def test_days_until_depleted_at_constant_demand(self) -> None:
        self.assertEqual(Forecast(2.0, 0.0, 0.0).days_until_depleted(10), 5.0)

    def test_empty_stock_is_depleted_now(self) -> None:
        self.assertEqual(Forecast(2.0, 0.0, 0.0).days_until_depleted(0), 0.0)

    def test_falling_demand_can_stop_before_stock_runs_out(self) -> None:
        self.assertIsNone(Forecast(1.0, -0.5, 0.0).days_until_depleted(100))

    def test_demand_over_sums_daily_demand(self) -> None:
        self.assertEqual(Forecast(1.0, 0.0, 0.0).demand_over(3), 3.0)
        self.assertEqual(Forecast(1.0, 0.0, 0.0).demand_over(-4), 0.0)

    def test_projection_runs_down_to_zero_and_stays_there(self) -> None:
        self.assertEqual(Forecast(1.0, 0.0, 0.0).projection(3.0, 4), [3.0, 2.0, 1.0, 0.0, 0.0])
