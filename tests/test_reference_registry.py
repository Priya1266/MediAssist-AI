import json
import unittest

from services.reference_registry import (
    build_dataset_summary,
    deduplicate_records,
    find_duplicate_conflicts,
    parse_dataset_bytes,
    set_data_quality_review_status,
    source_catalogue_status,
    validate_records_for_purpose,
)


class ReferenceRegistryTests(unittest.TestCase):
    def test_parse_json_records(self):
        payload = json.dumps([{"external_id": "A1", "title": "Reference row"}]).encode()
        records = parse_dataset_bytes(
            payload, "sample.json", source_name="Demo", source_url="https://example.org/data"
        )
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["external_id"], "A1")
        self.assertEqual(records[0]["review_status"], "not_reviewed")

    def test_parse_csv(self):
        payload = b"external_id,title,classification\nA1,Example,Source label"
        records = parse_dataset_bytes(payload, "sample.csv", source_name="Demo")
        self.assertEqual(records[0]["source_classification"], "Source label")

    def test_reject_missing_identity(self):
        with self.assertRaises(ValueError):
            parse_dataset_bytes(b"description\nOnly text", "sample.csv", source_name="Demo")

    def test_reject_bad_url(self):
        with self.assertRaises(ValueError):
            parse_dataset_bytes(
                b'[{"id":"1","title":"A","source_url":"javascript:alert(1)"}]',
                "sample.json", source_name="Demo"
            )

    def test_reject_unsupported_extension(self):
        with self.assertRaises(ValueError):
            parse_dataset_bytes(b"{}", "sample.xml", source_name="Demo")

    def test_deduplicate(self):
        payload = b'[{"id":"1","title":"A"},{"id":"1","title":"A"}]'
        records = parse_dataset_bytes(payload, "sample.json", source_name="Demo")
        unique, duplicates = deduplicate_records(records)
        self.assertEqual(len(unique), 1)
        self.assertEqual(duplicates, 1)

    def test_summary(self):
        payload = b'[{"id":"1","title":"A"},{"id":"2","title":"B"}]'
        records = parse_dataset_bytes(payload, "sample.json", source_name="Demo")
        summary = build_dataset_summary(records)
        self.assertEqual(summary["record_count"], 2)
        self.assertEqual(summary["records_by_source"], {"Demo": 2})

    def test_review_status_is_data_quality_only(self):
        payload = b'[{"id":"1","title":"A"}]'
        record = parse_dataset_bytes(payload, "sample.json", source_name="Demo")[0]
        reviewed = set_data_quality_review_status(
            record, "reviewed_for_data_quality", "Source fields checked"
        )
        self.assertIn("not clinical validation", reviewed["review_scope"].lower())

    def test_reject_invalid_review_status(self):
        with self.assertRaises(ValueError):
            set_data_quality_review_status({}, "clinically_approved")

    def test_source_status_not_checked_by_default(self):
        catalogue = {"Demo": {"url": "https://example.org", "description": "Example"}}
        status = source_catalogue_status(catalogue)
        self.assertEqual(status[0]["connectivity_status"], "not_checked")
        self.assertEqual(status[0]["lookup_status"], "not_performed")

    def test_preserve_nested_source_data(self):
        payload = json.dumps([{
            "id": "A1",
            "title": "Reference row",
            "metadata": {"category": "example"},
            "tags": ["one", "two"]
        }]).encode()

        records = parse_dataset_bytes(
            payload, "sample.json", source_name="Demo"
        )

        self.assertEqual(
            records[0]["source_record"]["metadata"]["category"],
            "example"
        )
        self.assertEqual(
            records[0]["source_record"]["tags"],
            ["one", "two"]
        )

    def test_invalid_timestamp_is_flagged(self):
        payload = json.dumps([{
            "id": "A1",
            "title": "Reference row",
            "source_updated_at": "not-a-date"
        }]).encode()

        records = parse_dataset_bytes(
            payload, "sample.json", source_name="Demo"
        )

        self.assertFalse(records[0]["source_timestamp_valid"])

    def test_valid_timestamp_is_recognized(self):
        payload = json.dumps([{
            "id": "A1",
            "title": "Reference row",
            "source_updated_at": "2026-12-01"
        }]).encode()

        records = parse_dataset_bytes(
            payload, "sample.json", source_name="Demo"
        )

        self.assertTrue(records[0]["source_timestamp_valid"])

    def test_interaction_reference_quality_warnings(self):
        payload = b'[{"id":"A1","title":"Example"}]'

        records = parse_dataset_bytes(
            payload, "sample.json", source_name="Demo"
        )

        report = validate_records_for_purpose(
            records, "interaction_reference"
        )

        self.assertGreater(report["warning_count"], 0)
        self.assertIn("warnings", report)

    def test_duplicate_conflict_detection(self):
        first = {
            "record_key": "same-key",
            "title": "Example",
            "external_id": "A1",
            "source_record": {"id": "A1", "title": "Example"}
        }

        second = {
            "record_key": "same-key",
            "title": "Example",
            "external_id": "A1",
            "source_record": {
                "id": "A1",
                "title": "Example",
                "description": "Different source content"
            }
        }

        conflicts = find_duplicate_conflicts([first, second])

        self.assertEqual(len(conflicts), 1)
        self.assertTrue(conflicts[0]["review_required"])


if __name__ == "__main__":
    unittest.main()
