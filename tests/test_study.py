import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from agent_eval import study
from agent_eval.evaluate import AXES, DUP, FIX, SCOPE, UNKNOWN
from agent_eval.jev import encode

FILE = Path(__file__).with_name("study.ndjson")
DATA = FILE.read_bytes()


class StudyTests(unittest.TestCase):
    def test_entry_points_offline(self):
        with (
            patch("agent_eval.jev.HTTPSConnection") as network,
            patch("agent_eval.jev.require_api_key") as key,
        ):
            for mode in ("dry-run", "mock"):
                with (
                    patch("sys.argv", ["study", mode, str(FILE)]),
                    redirect_stdout(io.StringIO()) as out,
                ):
                    study.main()
                report = json.loads(out.getvalue())
                self.assertEqual(report["mode"], mode)
                self.assertEqual(report["unique_requests"], 70)
                self.assertEqual("rows" in report, mode == "mock")
            network.assert_not_called()
            key.assert_not_called()

    def test_requests_and_collisions(self):
        send = Mock(side_effect=study.mock)
        report = study.study(DATA, send)
        self.assertEqual(send.call_count, 70)
        bodies = [call.args[0] for call in send.call_args_list]
        self.assertEqual(len(set(bodies)), 70)
        self.assertEqual(
            report["estimated_input_tokens"], sum(2 * len(b) + 512 for b in bodies)
        )
        self.assertEqual(
            report["estimated_nano_usd"], report["usage"]["standard_nano_usd"]
        )
        for body in bodies:
            self.assertLessEqual(len(body), 2048)
            payload = json.loads(body)
            self.assertEqual(set(payload), {"model", "state", "questions"})
            self.assertEqual(payload["model"], "jev-1.16.0")
            self.assertEqual(
                set(payload["questions"]),
                {a + "_" + q for a in AXES for q in ("yes", "sufficient")},
            )
            self.assertEqual(
                set(json.loads(payload["state"])),
                {
                    "requirement",
                    "cause",
                    "site",
                    "complete",
                    "reproduced",
                    "touched",
                    "after",
                },
            )
        rows = report["rows"]
        for i, axis in [(12, SCOPE), (14, FIX)]:
            self.assertNotEqual(
                rows[i]["expected"][axis], rows[i + 1]["expected"][axis]
            )
            self.assertEqual(rows[i]["scores"], rows[i + 1]["scores"])
            self.assertEqual(rows[i]["baseline"][axis], UNKNOWN)
        for split, n in (("development", 12), ("holdout", 60)):
            for axis in AXES:
                self.assertEqual(report[split]["baseline"][axis]["total"], n)
                self.assertEqual(report[split]["baseline"][axis]["dangerous_count"], 0)
        self.assertIn(17, report["holdout"]["candidate"]["active_excluded"])
        self.assertEqual(report["holdout"]["baseline"]["active_excluded"], [])
        self.assertIn(17, report["holdout"]["candidate"][DUP]["dangerous"])
        self.assertIn(17, report["holdout"]["candidate"][FIX]["dangerous"])

    def test_reject_before_first_attempt(self):
        send = Mock()
        lines = DATA.splitlines()

        def invalid(data, **limits):
            with self.assertRaises(ValueError):
                study.study(data, send, **limits)

        for field, value in (
            ("source", "https://invalid.example"),
            ("cause", "free text"),
            ("complete", 1),
            ("touched", None),
            ("site", []),
            ("requirement", {}),
        ):
            last = json.loads(lines[-1])
            last["features"][field] = value
            invalid(b"\n".join(lines[:-1] + [encode(last)]))
        invalid(DATA.replace(b'"scope":', b'"scope":"in","scope":', 1))
        invalid(DATA.replace(b'"scope":"in"', b'"scope":"other"', 1))
        invalid(DATA.replace(b'"expected":', b'"id":1,"expected":', 1))
        invalid(b"\n".join(lines[:-1] + lines[:1]))
        invalid(DATA + lines[0])
        invalid(b"\n".join(lines[:-1]))
        for cap in (0, True, 72 * 65536 + 1):
            invalid(DATA, token_cap=cap)
        for cap in (1, 200_000_001):
            invalid(DATA, nano_cap=cap)
        send.assert_not_called()

    def test_confidence_and_danger(self):
        f = json.loads(DATA.splitlines()[0])["features"]
        scores = dict.fromkeys(study.QUESTIONS, 0.9)
        scores["scope_sufficient"] = 0.79
        scores["duplicate_yes"] = 0.5
        scores["fixed_after_change_yes"] = 0.2
        self.assertEqual(
            study.candidate(f, scores), {SCOPE: UNKNOWN, DUP: UNKNOWN, FIX: "no"}
        )
        scores["duplicate_yes"] = 0.1
        self.assertEqual(study.candidate(f | {"complete": False}, scores)[DUP], UNKNOWN)
        rows = [
            {"id": i, "expected": {SCOPE: a}, "candidate": {SCOPE: p}}
            for i, (a, p) in enumerate(
                [("in", "out"), ("in", UNKNOWN), ("out", "out"), (UNKNOWN, "in")]
            )
        ]
        result = study.metrics(rows, "candidate", SCOPE)
        self.assertEqual(result["dangerous"], [0])
        self.assertEqual(result["confusion"]["in->unknown"], 1)
        self.assertEqual(result["coverage"], 0.75)
        self.assertEqual(result["labels"]["out"], {"precision": 0.5, "recall": 1})
        self.assertIsNone(result["labels"]["in"]["precision"])
        self.assertEqual(result["labels"]["in"]["recall"], 0)

    def test_actual_usage_and_no_retries(self):
        response = study.mock(b"")
        response["usage"]["input_tokens"] = 65536
        for limits, count in [
            ({"token_cap": 222000}, 4),
            ({"nano_cap": 10_000_000}, 4),
            ({"token_cap": 262144}, 4),
        ]:
            send = Mock(return_value=response)
            with self.assertRaises(ValueError):
                study.study(DATA, send, **limits)
            self.assertEqual(send.call_count, count)
        send = Mock(side_effect=TimeoutError)
        with self.assertRaises(TimeoutError):
            study.study(DATA, send)
        send.assert_called_once()

    def test_invalid_response_stops(self):
        response = study.mock(b"")
        for bad in (
            {"model": "other"},
            {"answers": {}},
            {"extra": 0},
            {"usage": {"input_tokens": True, "output_tokens": 0}},
            {"usage": {"input_tokens": 65537, "output_tokens": 0}},
            *(
                {
                    "answers": response["answers"]
                    | {"scope_yes": {"type": "noul", "noul": x}}
                }
                for x in (True, 1.1, float("nan"), "1")
            ),
        ):
            send = Mock(return_value=response | bad)
            with self.assertRaises(ValueError):
                study.study(DATA, send)
            send.assert_called_once()
