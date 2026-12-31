"""Static invariants for the scheduled placement experiment plan."""
import unittest
import json
from pathlib import Path

from campaign import plan
from scenario_screen import BACKGROUND
from strategy import PLACEMENTS, choose, predict, volume_score
from traffic import route, workload
from verify_schedule import verify
from selftest import synthetic_directory


class ScenarioTests(unittest.TestCase):
    def test_search_space_and_flow_labels(self):
        self.assertEqual(len(PLACEMENTS), 24)
        self.assertEqual(len(set(PLACEMENTS)), 24)
        background_pairs = {(s, d) for s, d, _ in BACKGROUND}
        for placement in PLACEMENTS:
            self.assertFalse(background_pairs & set(workload(placement).items()))

    def test_timing_exchange_changes_prediction_choice(self):
        jobs = plan("smoke", 1, 1)
        selected = {
            (job["scenario"], job["policy"]): job["placement"]
            for job in jobs
        }
        self.assertEqual(selected["A", "volume"], selected["B", "volume"])
        self.assertNotEqual(selected["A", "temporal"], selected["B", "temporal"])
        self.assertGreater(next(j["tie_count"] for j in jobs
                                if j["scenario"] == "B" and j["policy"] == "temporal"), 1)

    def test_error_plan_is_paired(self):
        jobs = plan("error", 2, 4)
        keys = {(j["scenario"], j["policy"]) for j in jobs}
        names = {j["scenario"] for j in jobs}
        self.assertEqual(len(names), 24)
        for name in names:
            self.assertTrue(all((name, policy) in keys
                                for policy in ("round_robin", "volume", "temporal")))
        for name in names:
            actual = next(j["actual"] for j in jobs if j["scenario"] == name)
            self.assertEqual(len(actual["prediction_error_cycles"]), 2)
            variants = {
                json.dumps(j["actual"], sort_keys=True)
                for j in jobs if j["scenario"] == name
            }
            self.assertEqual(len(variants), 1)

    def test_scheduled_output_verifier(self):
        with synthetic_directory() as out:
            placement = "0123"
            fg = workload(placement)
            spec = {
                "name": "fixture",
                "foreground_packets": 1,
                "foreground_start": 4,
                "background": [
                    {"src": 1, "dst": 15, "count": 2, "start": 0, "period": 1},
                    {"src": 8, "dst": 5, "count": 2, "start": 8, "period": 1},
                ],
            }
            (out / "placement.txt").write_text(placement)
            (out / "scenario.txt").write_text("fixture")
            (out / "scenario.json").write_text(json.dumps(spec))
            (out / "fg_packets.txt").write_text("1")
            lines = []
            sources = [(s, d, 4, 1, "F") for s, d in fg.items()]
            sources += [(1, 15, 0, 2, "B"), (8, 5, 8, 2, "B")]
            packet_id = 0
            for src, dst, start, count, kind in sources:
                for n in range(count):
                    cycle = start + n
                    lines.append(
                        f"0: cpu: Scheduled class={kind} cycle={cycle} source={src} destination={dst}"
                    )
                    packet_id += 1
                    for flit in range(5):
                        for hop, router in enumerate(route(src, dst)):
                            tick = (cycle + hop + flit) * 1000
                            lines.append(
                                f"{tick}: global: Router[{router}] Consuming: PacketId={packet_id} "
                                f"Id={flit} Type=2 Size=5 Vnet=2 Src Router={src} Dest Router={dst}"
                            )
                        tick = (cycle + len(route(src, dst)) + flit) * 1000
                        lines.append(
                            f"{tick}: system.ruby.network: Recieved flit: PacketId={packet_id} "
                            f"Id={flit} Type=2 Size=5 Vnet=2 Src Router={src} Dest Router={dst}"
                        )
            (out / "trace.log").write_text("\n".join(lines))
            result = verify(out)
            self.assertEqual(result["foreground_packets"], 12)
            self.assertEqual(result["background_packets"], 4)
            self.assertEqual(result["foreground_start_cycle"], 4)


if __name__ == "__main__":
    unittest.main()
