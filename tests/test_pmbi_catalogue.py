
import json
import unittest

from services.pmbi_catalogue import (
    parse_catalogue_bytes,
    detect_duplicates,
    build_catalogue_quality_report,
    update_review_status,
    export_catalogue_json,
)


class TestPMBICatalogue(unittest.TestCase):

    def setUp(self):
        self.sample = [
            {
                "product_code": "PMBI001",
                "product_name": "Example Product A",
                "pack_size": "10 tablets",
                "published_price": "25.00",
                "source_updated_at": "2026-12-01",
            },
            {
                "product_code": "PMBI002",
                "product_name": "Example Product B",
                "pack_size": "100 ml",
                "published_price": "40.00",
                "source_updated_at": "2026-12-01",
            },
        ]

    def test_json_import(self):
        data = json.dumps(self.sample).encode("utf-8")

        records = parse_catalogue_bytes(
            data,
            "catalogue.json",
        )

        self.assertEqual(len(records), 2)

    def test_csv_import(self):
        csv_data = (
            "product_code,product_name,pack_size,published_price\n"
            "PMBI001,Example Product A,10 tablets,25.00\n"
        ).encode("utf-8")

        records = parse_catalogue_bytes(
            csv_data,
            "catalogue.csv",
        )

        self.assertEqual(len(records), 1)
        self.assertEqual(
            records[0]["product_code"],
            "PMBI001",
        )

    def test_duplicate_detection(self):
        records = parse_catalogue_bytes(
            json.dumps(self.sample).encode("utf-8"),
            "catalogue.json",
        )

        combined = records + [records[0]]

        unique, duplicates = detect_duplicates(combined)

        self.assertEqual(len(unique), 2)
        self.assertEqual(len(duplicates), 1)

    def test_missing_fields(self):
        data = [
            {
                "product_code": "PMBI003",
                "product_name": "Example Product C",
            }
        ]

        records = parse_catalogue_bytes(
            json.dumps(data).encode("utf-8"),
            "catalogue.json",
        )

        self.assertIn(
            "published_price",
            records[0]["missing_fields"],
        )

    def test_quality_report(self):
        records = parse_catalogue_bytes(
            json.dumps(self.sample).encode("utf-8"),
            "catalogue.json",
        )

        report = build_catalogue_quality_report(records)

        self.assertEqual(report["total_records"], 2)
        self.assertEqual(report["complete_records"], 2)

    def test_review_status(self):
        records = parse_catalogue_bytes(
            json.dumps(self.sample).encode("utf-8"),
            "catalogue.json",
        )

        reviewed = update_review_status(
            records[0],
            "reviewed_for_data_quality",
            "Required fields checked.",
        )

        self.assertEqual(
            reviewed["review_status"],
            "reviewed_for_data_quality",
        )

    def test_json_export(self):
        records = parse_catalogue_bytes(
            json.dumps(self.sample).encode("utf-8"),
            "catalogue.json",
        )

        exported = export_catalogue_json(records)

        self.assertIsInstance(exported, bytes)

        parsed = json.loads(exported.decode("utf-8"))

        self.assertEqual(len(parsed), 2)


if __name__ == "__main__":
    unittest.main()
