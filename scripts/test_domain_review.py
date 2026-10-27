"""Review packet regressions, including false approval and document drift."""
import copy
import json
import re
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED

import domain_review_reference as review


class DomainReviewTests(unittest.TestCase):
    def setUp(self):
        self.packet = json.loads(review.PACKET.read_text(encoding="utf-8"))

    def test_all_literal_expected_answers(self):
        self.assertEqual(review.verify(self.packet), 50)

    def test_false_approval_and_runtime_activation_are_rejected(self):
        for key, value in [("status", "approved"), ("reviewed_by", ["invented-reviewer"]),
                           ("production_enabled", True)]:
            with self.subTest(key=key):
                packet = copy.deepcopy(self.packet)
                packet[key] = value
                with self.assertRaises(AssertionError):
                    review.verify(packet)

    def test_changed_answer_is_detected(self):
        case = next(c for c in self.packet["cases"] if c["id"] == "exactly-five")
        case["expected"]["candidate"] = True
        with self.assertRaisesRegex(AssertionError, "exactly-five"):
            review.verify(self.packet)

    def test_wafer_identity_cannot_be_counted_twice(self):
        case = next(c for c in self.packet["cases"] if c["kind"] == "tiles")
        case["input"]["groups"].append(case["input"]["groups"][0])
        with self.assertRaisesRegex(ValueError, "confirmed group"):
            review.evaluate("tiles", case["input"])

    def test_timestamp_does_not_silently_round_or_assign_timezone(self):
        for invalid in ["2026-10-27 10:00:00.0000001", "2026-10-27T10:00:00+09:00"]:
            with self.assertRaises(ValueError):
                review.time_key(invalid)

    def test_existing_api_and_sql_enum_sources(self):
        contract = json.loads((review.ROOT / "docs/api/API_CONTRACT.json").read_text(encoding="utf-8"))
        schemas = contract["components"]["schemas"]
        self.assertEqual(set(schemas["Execution"]["properties"]["pairing_status"]["enum"]), review.PAIRING)
        sql = (review.ROOT / "backend/storage/schema.sql").read_text(encoding="utf-8")
        for value in review.PAIRING:
            self.assertIn(f"'{value}'", sql)
        # Classification remains a distinct nullable axis in the API.
        classification = schemas["Incident"]["properties"]["classification"]
        enums = [part["enum"] for part in classification["anyOf"] if "enum" in part]
        self.assertEqual(set(enums[0]), review.CLASSIFICATIONS)

    def test_complete_fr_matrix_and_open_decisions(self):
        text = (review.ROOT / "docs/requirements/DOMAIN_DECISIONS.md").read_text(encoding="utf-8")
        rows = re.findall(r"^\| FR-(\d\d) \| (P0|P1|범위 밖) \| (.+)$", text, re.M)
        self.assertEqual([id for id, _, _ in rows], [f"{n:02}" for n in range(1, 23)])
        self.assertEqual([id for id, scope, _ in rows if scope == "P1"], ["13", "16", "17"])
        self.assertEqual([id for id, scope, _ in rows if scope == "범위 밖"], ["18"])
        for decision in self.packet["decisions"]:
            self.assertIn(f"| {decision['id']} |", text)

    def test_word_markdown_parity_including_non_fr_tables(self):
        self.assertEqual(review.check_document_parity(), 88)

    def test_word_content_drift_is_detected(self):
        folder = review.ROOT / "docs/requirements"
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            (target / "REQUIREMENTS_SPEC.md").write_bytes((folder / "REQUIREMENTS_SPEC.md").read_bytes())
            with ZipFile(folder / "REQUIREMENTS_SPEC.docx") as source:
                with ZipFile(target / "REQUIREMENTS_SPEC.docx", "w", ZIP_DEFLATED) as output:
                    for entry in source.infolist():
                        data = source.read(entry.filename)
                        if entry.filename == "word/document.xml":
                            data = data.replace("classification=null".encode(), "classification=core_error".encode(), 1)
                        output.writestr(entry, data)
            with self.assertRaisesRegex(AssertionError, "Word/MD"):
                review.check_document_parity(target)


if __name__ == "__main__":
    unittest.main()
