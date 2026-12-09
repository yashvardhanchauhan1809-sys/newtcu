import runpy
import sys
import unittest
from unittest import mock

from medsupply.models import Batch, Facility, Medicine, Network
from medsupply.policy import Policy

from .builders import AS_OF, make_network


def rebuild(net: Network, **changes: object) -> Network:
    fields = {
        "as_of": net.as_of,
        "facilities": net.facilities,
        "medicines": net.medicines,
        "batches": net.batches,
        "usage": net.usage,
        "distances_km": net.distances_km,
    }
    fields.update(changes)
    return Network(**fields)  # type: ignore[arg-type]


class ModelValidationTests(unittest.TestCase):
    def test_medicine_values_must_be_sensible(self) -> None:
        with self.assertRaises(ValueError):
            Medicine("X", "X", -1)
        with self.assertRaises(ValueError):
            Medicine("X", "X", 1, 0)

    def test_batch_units_cannot_be_negative(self) -> None:
        with self.assertRaises(ValueError):
            Batch("A", "M", "b", -1, AS_OF)

    def test_facility_identifiers_must_be_unique(self) -> None:
        net = make_network()
        with self.assertRaisesRegex(ValueError, "unique"):
            rebuild(net, facilities=(Facility("A", "a"), Facility("A", "b")))

    def test_batches_must_reference_known_facilities(self) -> None:
        net = make_network()
        extra = Batch("Z", "M", "x", 1, AS_OF)
        with self.assertRaisesRegex(ValueError, "unknown facility"):
            rebuild(net, batches=(*net.batches, extra))

    def test_every_facility_and_medicine_pair_needs_history(self) -> None:
        net = make_network()
        usage = {k: v for k, v in net.usage.items() if k != ("B", "M")}
        with self.assertRaisesRegex(ValueError, "no consumption history"):
            rebuild(net, usage=usage)

    def test_history_needs_two_days_and_no_negative_values(self) -> None:
        net = make_network()
        with self.assertRaisesRegex(ValueError, "two days"):
            rebuild(net, usage={**net.usage, ("A", "M"): (1.0,)})
        with self.assertRaisesRegex(ValueError, "negative"):
            rebuild(net, usage={**net.usage, ("A", "M"): (1.0, -2.0)})

    def test_history_for_an_unknown_pair_is_rejected(self) -> None:
        net = make_network()
        with self.assertRaisesRegex(ValueError, "unknown pair"):
            rebuild(net, usage={**net.usage, ("Z", "M"): (1.0, 1.0)})

    def test_routes_must_join_two_known_facilities(self) -> None:
        net = make_network()
        with self.assertRaisesRegex(ValueError, "known, different"):
            rebuild(net, distances_km={frozenset(("A", "Z")): 5.0})
        with self.assertRaisesRegex(ValueError, "cannot be negative"):
            rebuild(net, distances_km={frozenset(("A", "B")): -1.0})


class PolicyValidationTests(unittest.TestCase):
    def test_thresholds_must_be_ordered_and_positive(self) -> None:
        with self.assertRaises(ValueError):
            Policy(critical_days=20, warning_days=14)
        with self.assertRaises(ValueError):
            Policy(target_cover_days=5)
        with self.assertRaises(ValueError):
            Policy(km_per_day=0)
        with self.assertRaises(ValueError):
            Policy(service_level_z=-1)


class EntryPointTests(unittest.TestCase):
    def test_python_dash_m_runs_the_command_line(self) -> None:
        with (
            mock.patch.object(sys, "argv", ["medsupply", "--version"]),
            self.assertRaises(SystemExit) as ctx,
        ):
            runpy.run_module("medsupply", run_name="__main__")
        self.assertEqual(ctx.exception.code, 0)
