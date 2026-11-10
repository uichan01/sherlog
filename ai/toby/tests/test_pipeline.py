"""Exercise the complete packaged pipeline without contacting an LLM."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ai.toby import run_pipeline


class PipelineSmokeTest(unittest.TestCase):
    def test_parse_detect_and_prepare_llm_context(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            target = root / "target"
            target.mkdir()
            (target / "sequence.log").write_text(
                "[2026/10/30 10:00:00.000][PM1] [FUNC_FNC_PROC] ===> Run PROCESS mode. Recipe TEST.rcp\n"
                "[2026/10/30 10:00:00.100][PM1] [FUNC_FNC_PROC] ===> Run 1 Step [Etch]\n"
                "[2026/10/30 10:00:03.000][PM1] [FUNC_FNC_PROC] ===> End mode [ABORTED]\n",
                encoding="utf-8")
            (target / "gas.log").write_text(
                "[2026/10/30 10:00:00.200][PM1] [GAS_CTRL] ===> Run SETFLOW mode.\n"
                "[2026/10/30 10:00:00.300][PM1] [GAS_CTRL] Setpoint : 10.0 slm\n"
                "[2026/10/30 10:00:01.000][PM1] [GAS_CTRL] Flow measured : 0.2 slm\n"
                "[2026/10/30 10:00:02.000][PM1] [GAS_CTRL] ERROR Flow below setpoint\n"
                "[2026/10/30 10:00:02.100][PM1] [GAS_CTRL] ===> End SETFLOW mode [ABORTED]\n",
                encoding="utf-8")
            output = root / "output"
            result = run_pipeline(target, output, dry_run=True)
            self.assertEqual("DRY_RUN", result["status"])
            self.assertEqual(1, result["ingest"]["processes"])
            self.assertGreater(result["incident_count"], 0)
            self.assertTrue((output / "incidents.json").exists())
            self.assertTrue((output / "analysis.json").exists())
            self.assertTrue(any(x["source_file"] == "gas.log" for x in
                                result["initial_context"]["protected_raw_events"]))
            with self.assertRaises(FileExistsError):
                run_pipeline(target, output, dry_run=True)


if __name__ == "__main__":
    unittest.main()
