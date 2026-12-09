import unittest
from dataclasses import replace
from datetime import timedelta

from medsupply.analysis import analyse, batch_waste, classify, expiry_alerts
from medsupply.forecast import Forecast
from medsupply.models import Batch, Status
from medsupply.policy import Policy

from .builders import AS_OF, make_network


class ClassifyTests(unittest.TestCase):
    def test_thresholds_are_inclusive_on_the_risky_side(self) -> None:
        policy = Policy()
        self.assertIs(classify(None, policy), Status.HEALTHY)
        self.assertIs(classify(14.1, policy), Status.HEALTHY)
        self.assertIs(classify(14.0, policy), Status.WARNING)
        self.assertIs(classify(7.1, policy), Status.WARNING)
        self.assertIs(classify(7.0, policy), Status.CRITICAL)
        self.assertIs(classify(0.0, policy), Status.CRITICAL)


class AnalyseTests(unittest.TestCase):
    def test_low_stock_is_critical_with_cover_and_stockout_date(self) -> None:
        line = analyse(make_network(stock_a=5), Policy())[("A", "M")]
        self.assertIs(line.status, Status.CRITICAL)
        self.assertEqual(line.cover, 5.0)
        self.assertEqual(line.stockout, AS_OF + timedelta(days=5))

    def test_spare_stock_is_what_remains_above_the_donor_reserve(self) -> None:
        line = analyse(make_network(stock_b=200), Policy())[("B", "M")]
        self.assertEqual(line.spare_units, 200 - 14)

    def test_expired_stock_is_not_counted_as_usable(self) -> None:
        net = make_network(stock_a=50)
        expired = Batch("A", "M", "OLD", 40, AS_OF - timedelta(days=1))
        line = analyse(replace(net, batches=(*net.batches, expired)), Policy())[("A", "M")]
        self.assertEqual((line.usable_units, line.expired_units), (50, 40))
        self.assertIs(line.status, Status.HEALTHY)

    def test_zero_stock_without_demand_is_not_a_stockout(self) -> None:
        line = analyse(make_network(stock_a=0, rate_a=0.0), Policy())[("A", "M")]
        self.assertIsNone(line.cover)
        self.assertIs(line.status, Status.HEALTHY)

    def test_zero_stock_with_demand_is_critical(self) -> None:
        line = analyse(make_network(stock_a=0), Policy())[("A", "M")]
        self.assertIs(line.status, Status.CRITICAL)
        self.assertEqual(line.cover, 0.0)


class WasteTests(unittest.TestCase):
    def test_earliest_expiry_is_consumed_first(self) -> None:
        forecast = Forecast(1.0, 0.0, 0.0)
        batches = (
            Batch("A", "M", "1", 10, AS_OF + timedelta(days=5)),
            Batch("A", "M", "2", 50, AS_OF + timedelta(days=100)),
        )
        self.assertEqual(batch_waste(batches, forecast, AS_OF), [5, 0])

    def test_a_batch_that_has_expired_is_wasted_entirely(self) -> None:
        batch = Batch("A", "M", "1", 7, AS_OF)
        self.assertEqual(batch_waste((batch,), Forecast(1.0, 0.0, 0.0), AS_OF), [7])

    def test_expiry_alerts_carry_actions(self) -> None:
        net = make_network(stock_b=200, shelf_b=40)  # 160 units of B's stock would expire
        alerts = expiry_alerts(net, analyse(net, Policy()), Policy())
        b_alert = next(a for a in alerts if a.facility == "B")
        self.assertEqual(b_alert.waste, 160)
        self.assertIn("redistribute", b_alert.action)

    def test_expired_batches_are_marked_for_disposal(self) -> None:
        net = make_network()
        expired = Batch("A", "M", "OLD", 3, AS_OF - timedelta(days=2))
        net = replace(net, batches=(*net.batches, expired))
        alerts = expiry_alerts(net, analyse(net, Policy()), Policy())
        self.assertIn("dispose", next(a for a in alerts if a.batch_id == "OLD").action)
