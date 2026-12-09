import unittest
from dataclasses import replace

from medsupply.analysis import analyse
from medsupply.models import Network, Urgency
from medsupply.planning import Transfer, plan_procurement, plan_transfers
from medsupply.policy import Policy

from .builders import make_network


def transfers_for(net: Network, policy: Policy | None = None) -> list[Transfer]:
    policy = policy or Policy()
    return plan_transfers(net, analyse(net, policy), policy)


class TransferTests(unittest.TestCase):
    def test_recipient_is_filled_to_target_cover(self) -> None:
        (transfer,) = transfers_for(make_network())
        self.assertEqual((transfer.source, transfer.target, transfer.units), ("B", "A", 16))
        self.assertEqual(transfer.status.value, "pending_approval")

    def test_donor_keeps_its_reserve(self) -> None:
        (transfer,) = transfers_for(make_network(stock_b=20))
        self.assertEqual(transfer.units, 6)

    def test_no_transfer_beyond_the_maximum_distance(self) -> None:
        self.assertEqual(transfers_for(make_network(km=400.0)), [])

    def test_no_transfer_without_a_recorded_route(self) -> None:
        self.assertEqual(transfers_for(replace(make_network(), distances_km={})), [])

    def test_stock_must_arrive_before_the_recipient_runs_out(self) -> None:
        policy = Policy(max_distance_km=5000, km_per_day=100)  # 1000 km takes 10 days
        self.assertEqual(transfers_for(make_network(km=1000.0), policy), [])

    def test_batches_too_close_to_expiry_are_not_shipped(self) -> None:
        self.assertEqual(transfers_for(make_network(shelf_b=10)), [])

    def test_stock_that_would_expire_at_the_donor_is_reported_as_avoided_waste(self) -> None:
        (transfer,) = transfers_for(make_network(shelf_b=40))
        self.assertEqual(transfer.waste_avoided, 16)

    def test_zero_demand_donor_does_not_break_planning(self) -> None:
        # Regression: a donor with no forecast demand used to crash the reason text.
        (transfer,) = transfers_for(make_network(rate_b=0.0))
        self.assertEqual(transfer.source, "B")
        self.assertIn("can spare", transfer.reason)

    def test_vehicle_capacity_splits_a_need_into_trips(self) -> None:
        transfers = transfers_for(make_network(), Policy(vehicle_capacity_units=10))
        self.assertEqual([t.units for t in transfers], [10, 6])


class ProcurementTests(unittest.TestCase):
    def test_no_order_while_stock_is_above_the_reorder_point(self) -> None:
        net = make_network(stock_a=100)
        self.assertEqual(plan_procurement(net, analyse(net, Policy()), [], Policy()), [])

    def test_order_is_expedited_when_stock_runs_out_before_delivery(self) -> None:
        net = make_network(stock_a=2, stock_b=5)  # B is itself short, so it cannot donate
        policy = Policy()
        order = next(
            o for o in plan_procurement(net, analyse(net, policy), [], policy) if o.facility == "A"
        )
        self.assertIs(order.urgency, Urgency.EXPEDITE)
        self.assertEqual(order.units, 22)  # 24 units of demand, minus the 2 held

    def test_order_is_rounded_up_to_whole_packs(self) -> None:
        net = make_network(stock_a=2, stock_b=5, pack=10)
        order = next(
            o
            for o in plan_procurement(net, analyse(net, Policy()), [], Policy())
            if o.facility == "A"
        )
        self.assertEqual(order.units, 30)
