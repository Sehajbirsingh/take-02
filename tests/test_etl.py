import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from warehouse.build import build_database, verify_database


class WarehouseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.path = Path(cls.tmp.name) / "small.sqlite3"
        build_database(cls.path, small=True)
        cls.db = sqlite3.connect(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.tmp.cleanup()

    def one(self, sql):
        return self.db.execute(sql).fetchone()[0]

    def test_revision_precedence_and_audit(self):
        self.assertEqual(self.one("SELECT COUNT(*) FROM etl_audit"), 6)
        for raw, accepted, duplicated, rejected in self.db.execute(
            "SELECT raw_rows, accepted_rows, duplicate_rows, rejected_rows FROM etl_audit"
        ):
            self.assertEqual(raw, accepted + duplicated + rejected)
            self.assertGreater(duplicated, 0)
        self.assertEqual(self.one("SELECT province FROM dim_warehouse WHERE warehouse_id='WH-03'"), "MB")
        self.assertEqual(self.one("SELECT COUNT(*) FROM etl_rejects"), 10)
        self.assertEqual(self.one("SELECT COUNT(*) FROM fact_order_item WHERE item_id LIKE 'I-BAD%'"), 0)
        self.assertGreater(self.one("SELECT COUNT(*) FROM raw_orders WHERE sale_date LIKE '%/%'"), 0)
        self.assertEqual(self.one("SELECT COUNT(*) FROM fact_order WHERE sale_date LIKE '%/%'"), 0)
        self.assertEqual(self.one("SELECT COUNT(*) FROM fact_order WHERE order_id != UPPER(TRIM(order_id))"), 0)

    def test_no_return_fanout(self):
        verify_database(self.db)
        example = self.db.execute("""
            SELECT o.sale_date, i.product_id FROM fact_return r JOIN fact_order_item i USING (item_id)
            JOIN fact_order o USING (order_id) GROUP BY i.item_id HAVING COUNT(*) > 1 LIMIT 1
        """).fetchone()
        self.assertIsNotNone(example)
        expected_sales = self.db.execute("""
            SELECT SUM(i.sales_cents) FROM fact_order_item i JOIN fact_order o USING (order_id)
            WHERE o.sale_date=? AND i.product_id=?
        """, example).fetchone()[0]
        mart_sales = self.db.execute(
            "SELECT sales_cents FROM mart_product_day WHERE sale_date=? AND product_id=?", example
        ).fetchone()[0]
        self.assertEqual(mart_sales, expected_sales)
        self.assertFalse(self.one("""
            SELECT COUNT(*) FROM (
                SELECT r.item_id FROM fact_return r JOIN fact_order_item i USING (item_id)
                GROUP BY r.item_id HAVING SUM(r.units_returned) > i.units_sold
            )
        """))
        self.assertFalse(self.one("SELECT COUNT(*) FROM fact_return WHERE disposition='DAMAGED' AND recovered_cost_cents != 0"))

    def test_complete_window_and_weighted_margin_reversal(self):
        self.assertEqual(self.db.execute("SELECT MIN(sale_date),MAX(sale_date) FROM fact_order").fetchone(),
                         ("2025-01-01", "2026-11-27"))
        self.assertLessEqual(self.one("SELECT MAX(return_date) FROM fact_return"), "2026-11-27")
        sale_margin, contribution, average_day, weighted, days = self.db.execute("""
            WITH daily AS (
                SELECT sales_cents - cogs_cents AS sale_margin,
                       sales_cents - cogs_cents - refund_cents + recovered_cost_cents - handling_cents AS contribution,
                       sales_cents-refund_cents AS net_revenue
                FROM mart_product_day WHERE product_id='SKU-0042' AND sale_date >= '2026-11-01'
            )
            SELECT SUM(sale_margin), SUM(contribution), AVG(1.0 * contribution / NULLIF(net_revenue, 0)),
                   1.0 * SUM(contribution) / SUM(net_revenue), COUNT(*) FROM daily
        """).fetchone()
        self.assertEqual(days, 27)
        self.assertGreater(sale_margin, 0)
        self.assertLess(contribution, 0)
        self.assertGreater(average_day, 0)
        self.assertLess(weighted, 0)

    def test_rebuild_is_reproducible_and_failure_preserves_database(self):
        original_bytes = self.path.read_bytes()
        with patch("warehouse.build.verify_database", side_effect=RuntimeError("injected failure")):
            with self.assertRaisesRegex(RuntimeError, "injected failure"):
                build_database(self.path, small=True)
        self.assertEqual(self.path.read_bytes(), original_bytes)
        self.assertFalse(list(self.path.parent.glob("*.building")))
        other = Path(self.tmp.name) / "repeat.sqlite3"
        build_database(other, small=True)
        with closing(sqlite3.connect(other)) as second:
            sql = "SELECT * FROM mart_product_day ORDER BY sale_date, product_id"
            self.assertEqual(second.execute(sql).fetchall(), self.db.execute(sql).fetchall())


if __name__ == "__main__":
    unittest.main()
