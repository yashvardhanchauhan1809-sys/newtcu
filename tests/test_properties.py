import json
import random
import unittest
from datetime import timedelta

from medsupply.analysis import analyse
from medsupply.models import Batch, Facility, Medicine, Network, Status
from medsupply.planning import plan_procurement, plan_transfers
from medsupply.policy import Policy
from medsupply.snapshot import build_snapshot

from .builders import AS_OF


def random_network(rng: random.Random) -> Network:
    facility_ids = [chr(ord("A") + i) for i in range(rng.randint(2, 4))]
    medicines = tuple(
        Medicine(f"M{i}", f"Medicine {i}", rng.randint(0, 7), rng.choice([1, 10]))
        for i in range(rng.randint(1, 3))
    )
    batches: list[Batch] = []
    usage: dict[tuple[str, str], tuple[float, ...]] = {}
    for facility in facility_ids:
        for medicine in medicines:
            for number in range(rng.randint(0, 2)):
                expiry = AS_OF + timedelta(days=rng.randint(-5, 400))  # some already expired
                batches.append(
                    Batch(facility, medicine.id, f"{facility}{medicine.id}{number}",
                          rng.randint(0, 300), expiry)
                )  # fmt: skip
            base = rng.choice([0.0, 0.5, 2.0, 15.0])
            usage[(facility, medicine.id)] = tuple(
                round(max(0.0, base + rng.gauss(0, base * 0.2)), 2) for _ in range(28)
            )
    distances = {
        frozenset((a, b)): float(rng.randint(1, 600))
        for i, a in enumerate(facility_ids)
        for b in facility_ids[i + 1 :]
        if rng.random() < 0.8
    }
    return Network(
        as_of=AS_OF,
        facilities=tuple(Facility(f, f"Facility {f}") for f in facility_ids),
        medicines=medicines,
        batches=tuple(batches),
        usage=usage,
        distances_km=distances,
    )


class RandomisedInvariantTests(unittest.TestCase):
    def test_plans_obey_their_constraints_for_random_networks(self) -> None:
        rng = random.Random(7)
        policy = Policy()
        for _ in range(60):
            net = random_network(rng)
            lines = analyse(net, policy)
            transfers = plan_transfers(net, lines, policy)
            shipped: dict[tuple[str, str], int] = {}
            for transfer in transfers:
                donor = lines[(transfer.source, transfer.medicine)]
                recipient = lines[(transfer.target, transfer.medicine)]
                self.assertIs(donor.status, Status.HEALTHY)
                self.assertIsNot(recipient.status, Status.HEALTHY)
                self.assertGreater(transfer.units, 0)
                self.assertLessEqual(transfer.units, policy.vehicle_capacity_units)
                self.assertLess(transfer.transit_days, recipient.cover)  # arrives in time
                key = (transfer.source, transfer.medicine)
                shipped[key] = shipped.get(key, 0) + transfer.units
            for key, units in shipped.items():
                self.assertLessEqual(units, lines[key].spare_units)
            for order in plan_procurement(net, lines, transfers, policy):
                self.assertGreater(order.units, 0)
                self.assertEqual(order.units % net.medicine(order.medicine).pack_size, 0)
            for line in lines.values():
                total = sum(b.units for b in net.batches_for(line.facility, line.medicine))
                self.assertTrue(0 <= line.waste <= total)
            json.dumps(build_snapshot(net, policy, today=AS_OF))
