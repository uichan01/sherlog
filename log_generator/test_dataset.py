import json
import tempfile
import unittest
from pathlib import Path

from generate_dataset import generate
from validate_dataset import validate_run


class DatasetTests(unittest.TestCase):
    def test_scenarios_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second:
            for scenario in ("S0", "S1", "S2", "S3", "S4", "S5"):
                a = generate(scenario, 2, 42, Path(first), 0.15, 0.05)
                b = generate(scenario, 2, 42, Path(second), 0.15, 0.05)
                for left, right in zip(a, b):
                    self.assertEqual([], validate_run(left))
                    log_files = list((left / "logs").rglob("*.log"))
                    log_lines = sum(len(path.read_text(encoding="utf-8").splitlines()) for path in log_files)
                    self.assertGreaterEqual(len(log_files), 140)
                    self.assertGreaterEqual(log_lines, 6500)
                    left_files = sorted(p.relative_to(left) for p in left.rglob("*") if p.is_file())
                    right_files = sorted(p.relative_to(right) for p in right.rglob("*") if p.is_file())
                    self.assertEqual(left_files, right_files)
                    for rel in left_files:
                        self.assertEqual((left / rel).read_bytes(), (right / rel).read_bytes())

    def test_rewrites_only_its_own_run_folders(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            real = root / "S1_001" / "logs" / "20261006"  # 실제 로그 폴더를 잘못 가리킨 경우
            real.mkdir(parents=True)
            (real / "sequence_10.log").write_text("real", encoding="utf-8")
            with self.assertRaises(ValueError):
                generate("S1", 1, 42, root, 0.15, 0.05)
            self.assertEqual((real / "sequence_10.log").read_text(encoding="utf-8"), "real")
            self.assertFalse((root / "S1_001" / "metadata.json").exists())  # 아무것도 쓰지 않았다

            own = root / "own"
            first = generate("S2", 1, 42, own, 0.15, 0.05)[0]
            before = {p.relative_to(first): p.read_bytes() for p in first.rglob("*") if p.is_file()}
            generate("S2", 1, 42, own, 0.15, 0.05)  # 자기가 만든 폴더는 다시 쓴다
            self.assertEqual(before, {p.relative_to(first): p.read_bytes() for p in first.rglob("*") if p.is_file()})

    def test_mapping_tamper_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            run = generate("S2", 1, 7, Path(temp), 0.15, 0.05)[0]
            mapping_path = run / "event_mapping.json"
            mapping = json.loads(mapping_path.read_text(encoding="utf-8"))
            mapping["EVT-0001"][0]["line"] = 99999
            mapping_path.write_text(json.dumps(mapping), encoding="utf-8")
            self.assertTrue(any("missing source location" in error for error in validate_run(run)))

    def test_post_runs_after_every_successful_proc(self):
        with tempfile.TemporaryDirectory() as temp:
            for scenario, target_post in (("S0", 1), ("S1", 0)):  # S1의 대상 PROC는 중단되어 POST가 없다
                with self.subTest(scenario=scenario):
                    run = generate(scenario, 1, 42, Path(temp), 0.15, 0.05)[0]
                    metadata = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
                    self.assertEqual(metadata["background_process_runs"] + target_post, metadata["post_process_runs"])
                    self.assertTrue(list((run / "logs").rglob("FUNC_FNC_POST_*.log")))
                    sequence = "\n".join(p.read_text(encoding="utf-8") for p in (run / "logs").rglob("sequence_*.log"))
                    self.assertEqual(metadata["post_process_runs"], sequence.count("[FUNC_FNC_POST] ===> Run PROCESS"))

    def test_missing_post_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            run = generate("S0", 1, 42, Path(temp), 0.15, 0.05)[0]
            for path in (run / "logs").rglob("*.log"):  # POST 실행을 모두 PROC로 바꾼다(두 파일의 같은 줄을 함께)
                text = path.read_text(encoding="utf-8")
                path.write_text(text.replace("[FUNC_FNC_POST] ===> Run PROCESS", "[FUNC_FNC_PROC] ===> Run PROCESS"), encoding="utf-8")
            self.assertIn("PROC/POST set mismatch", validate_run(run))

    def test_daily_scams_alarm_file(self):
        with tempfile.TemporaryDirectory() as temp:
            for scenario, scenario_alarms in (("S0", 0), ("S5", 2), ("RS1", 1)):
                with self.subTest(scenario=scenario):
                    run = generate(scenario, 1, 42, Path(temp), 0.15, 0.05)[0]
                    truth = json.loads((run / "ground_truth.json").read_text(encoding="utf-8"))
                    metadata = json.loads((run / "metadata.json").read_text(encoding="utf-8"))
                    self.assertEqual(["20261006.log"], [f.name for f in (run / "alarm").glob("*.log")])
                    self.assertEqual(scenario_alarms, len(truth["scams_alarm_lines"]))
                    self.assertEqual(1, len(metadata["scams_missing_severity_lines"]))  # 일부러 넣은 형식 편차
                    self.assertEqual([], validate_run(run))

    def test_scams_time_mismatch_is_detected(self):
        with tempfile.TemporaryDirectory() as temp:
            run = generate("RS1", 1, 42, Path(temp), 0.15, 0.05)[0]
            item = json.loads((run / "ground_truth.json").read_text(encoding="utf-8"))["scams_alarm_lines"][0]
            path = run / "alarm" / item["file"]
            lines = path.read_text(encoding="utf-8").splitlines()
            line = lines[item["line"] - 1]
            lines[item["line"] - 1] = f"{line[:21]}{(int(line[21:24]) + 1) % 1000:03d}{line[24:]}"  # 1ms 어긋나게
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
            self.assertIn("SCAMS alarm does not match scenario alarm", validate_run(run))

    def test_labels_cover_every_line_outside_llm_input(self):
        with tempfile.TemporaryDirectory() as temp:
            run = generate("RS0", 1, 42, Path(temp), 0.15, 0.05)[0]
            inputs = [*(run / "logs").rglob("*"), *(run / "alarm").rglob("*")]
            self.assertFalse([p for p in inputs if "label" in p.name])  # LLM 입력 폴더에는 정답이 없다
            lines = sum(len(p.read_text(encoding="utf-8").splitlines()) for p in inputs if p.suffix == ".log")
            labels = (run / "labels.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, len(labels))
            self.assertEqual([], validate_run(run))
            (run / "labels.jsonl").write_text("".join(line + "\n" for line in labels[1:]), encoding="utf-8")
            self.assertIn("labels do not cover every line once", validate_run(run))

    def test_realistic_abort_and_interruption_scenarios(self):
        with tempfile.TemporaryDirectory() as temp:
            for scenario in ("RS0", "RS1", "RS2"):
                with self.subTest(scenario=scenario):
                    run = generate(scenario, 1, 42, Path(temp), 0.15, 0.05)[0]
                    self.assertEqual([], validate_run(run))
                    truth = json.loads((run / "ground_truth.json").read_text(encoding="utf-8"))
                    mapping = json.loads((run / "event_mapping.json").read_text(encoding="utf-8"))

                    def event_line(event_id):
                        pos = next(p for p in mapping[event_id] if "sequence_" not in p["file"])
                        return (run / "logs" / pos["file"]).read_text(encoding="utf-8").splitlines()[pos["line"] - 1]

                    if scenario == "RS0":
                        self.assertIn("Gas flow below setpoint", event_line(truth["core_error_ids"][0]))
                        self.assertEqual(5, len(truth["propagation_event_ids"]))
                        self.assertTrue(all("ABORTED" in event_line(eid) for eid in truth["propagation_event_ids"][0:2]))
                    elif scenario == "RS1":
                        self.assertFalse(truth["core_error_ids"])
                        self.assertIn("ALARM OCCURRED", event_line(truth["related_alarm_event_ids"][0]))
                        self.assertEqual("ABORTED", truth["expected_process_status"])
                    else:
                        self.assertEqual("INTERRUPTED", truth["expected_process_status"])
                        self.assertFalse(truth["propagation_event_ids"])
                        self.assertIn("Start.", event_line(truth["anomaly_details"]["open_subfunction_start_event_id"]))
                        sequence = "\n".join(p.read_text(encoding="utf-8") for p in (run / "logs").rglob("sequence_*.log"))
                        self.assertNotIn("Run ABORTED.", sequence)


if __name__ == "__main__":
    unittest.main()
