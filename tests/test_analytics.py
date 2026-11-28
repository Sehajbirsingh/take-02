import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path

from warehouse.analytics import connect, list_products, product_margin


SCHEMA = """
    CREATE TABLE mart_product_day (
        sale_date TEXT, product_id TEXT, product_name TEXT, category TEXT,
        units_sold INTEGER, sales_cents INTEGER, cogs_cents INTEGER,
        refund_cents INTEGER, recovered_cost_cents INTEGER, handling_cents INTEGER,
        PRIMARY KEY (product_id, sale_date)
    )
"""
FIRST = date(2026, 1, 1)
SECOND = date(2026, 1, 2)
THIRD = date(2026, 1, 3)


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.addCleanup(self.conn.close)
        self.conn.execute(SCHEMA)
        self.conn.executemany(
            "INSERT INTO mart_product_day VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (SECOND.isoformat(), "tea", "Tea", "Drinks", 5, 1250, 1000, 250, 100, 100),
                (FIRST.isoformat(), "tea", "Tea", "Drinks", 40, 10000, 2000, 1000, 200, 100),
                (THIRD.isoformat(), "tea", "Tea", "Drinks", 1, 100, 60, 100, 50, 5),
                (FIRST.isoformat(), "jam", "Jam", "Food", 0, 0, 0, 0, 0, 0),
            ],
        )

    def test_period_rate_uses_totals_and_includes_both_endpoints(self):
        report = product_margin(self.conn, FIRST, SECOND, "tea")
        self.assertEqual(report["product_id"], "tea")
        self.assertEqual(report["product_name"], "Tea")
        self.assertEqual(report["category"], "Drinks")
        expected = {
            "units_sold": 45, "sales_cents": 11250, "cogs_cents": 3000,
            "refund_cents": 1250, "recovered_cost_cents": 300, "handling_cents": 200,
            "net_sales_cents": 10000, "gross_profit_cents": 8250, "contribution_cents": 7100,
        }
        for field, total in expected.items():
            with self.subTest(field=field):
                self.assertEqual(report[field], total)
        self.assertAlmostEqual(report["gross_margin_pct"], 100 * 8250 / 11250)
        self.assertAlmostEqual(report["margin_pct"], 71.0)
        self.assertAlmostEqual(report["avg_daily_margin_pct"], (100 * 7100 / 9000 + 0) / 2)
        self.assertEqual([day["sale_date"] for day in report["daily"]], ["2026-01-01", "2026-01-02"])
        self.assertEqual([day["contribution_cents"] for day in report["daily"]], [7100, 0])

    def test_fully_refunded_day_contributes_to_period_profit(self):
        single = product_margin(self.conn, THIRD, THIRD, "tea")
        self.assertEqual(single["contribution_cents"], -15)
        self.assertEqual(single["gross_margin_pct"], 40.0)
        self.assertIsNone(single["margin_pct"])
        self.assertIsNone(single["avg_daily_margin_pct"])

        period = product_margin(self.conn, FIRST, THIRD, "tea")
        self.assertAlmostEqual(period["margin_pct"], 70.85)
        self.assertAlmostEqual(period["avg_daily_margin_pct"], (100 * 7100 / 9000) / 2)

    def test_zero_sales_and_missing_data(self):
        existing = product_margin(self.conn, FIRST, FIRST, "jam")
        self.assertIsNone(existing["gross_margin_pct"])
        self.assertIsNone(existing["margin_pct"])
        self.assertIsNone(product_margin(self.conn, SECOND, THIRD, "jam"))
        self.assertIsNone(product_margin(self.conn, FIRST, THIRD, "missing"))

    def test_products_have_one_sorted_entry_each(self):
        self.assertEqual(list_products(self.conn), [
            {"product_id": "jam", "product_name": "Jam", "category": "Food"},
            {"product_id": "tea", "product_name": "Tea", "category": "Drinks"},
        ])

    def test_read_only_connection_accepts_paths_with_uri_characters(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "retail #1?.sqlite"
            with closing(sqlite3.connect(path)) as writable:
                writable.execute(SCHEMA)
            with closing(connect(path)) as read_only:
                self.assertIs(read_only.row_factory, sqlite3.Row)
                self.assertEqual(list_products(read_only), [])
                with self.assertRaises(sqlite3.OperationalError):
                    read_only.execute("DELETE FROM mart_product_day")
            missing = Path(directory) / "missing.sqlite"
            with self.assertRaises(sqlite3.OperationalError):
                connect(missing)
            self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
