"""Build the complete local retail warehouse with Python's standard library."""
import argparse
import os
from pathlib import Path
import sqlite3
import tempfile
import time

from .etl import load_clean_tables
from .synthetic import SEED, SNAPSHOT, START, generate_sources

MODULE_DIR = Path(__file__).resolve().parent
DEFAULT_DB = MODULE_DIR.parent / "data" / "retail.sqlite3"


def verify_database(connection):
    integrity = connection.execute("PRAGMA quick_check").fetchone()[0]
    if integrity != "ok" or connection.execute("PRAGMA foreign_key_check").fetchone():
        raise RuntimeError("Warehouse integrity check failed")
    # Each source monetary total must reconcile exactly, even when multiple
    # returns reference one item. Check each component, not just the margin.
    item_totals = connection.execute(
        "SELECT SUM(units_sold), SUM(sales_cents), SUM(cogs_cents) FROM fact_order_item"
    ).fetchone()
    return_totals = connection.execute(
        "SELECT SUM(refund_cents), SUM(recovered_cost_cents), SUM(handling_cents) FROM fact_return"
    ).fetchone()
    mart_totals = connection.execute("""
        SELECT SUM(units_sold), SUM(sales_cents), SUM(cogs_cents),
               SUM(refund_cents), SUM(recovered_cost_cents), SUM(handling_cents) FROM mart_product_day
    """).fetchone()
    if tuple(item_totals) + tuple(return_totals) != tuple(mart_totals):
        raise RuntimeError("Product-day mart failed reconciliation")


def build_database(path=DEFAULT_DB, *, small=False):
    """Prepare an isolated file, verify it, then atomically replace the target."""
    path = Path(path).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".building", dir=path.parent)
    os.close(fd)
    try:
        connection = sqlite3.connect(temp_name)
        try:
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connection.executescript((MODULE_DIR / "schema.sql").read_text())
            generate_sources(connection, small=small)
            load_clean_tables(connection)
            connection.executemany("INSERT INTO warehouse_metadata VALUES (?, ?)", [
                ("currency", "CAD"), ("period_start", START.isoformat()), ("snapshot_date", SNAPSHOT.isoformat()),
                ("seed", str(SEED)), ("build_size", "small" if small else "full"),
                ("return_attribution", "original sale date"),
            ])
            connection.executescript((MODULE_DIR / "mart.sql").read_text())
            verify_database(connection)
            connection.commit()
        finally:
            connection.close()
        os.replace(temp_name, path)
    finally:
        Path(temp_name).unlink(missing_ok=True)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB, help="SQLite destination (default: data/retail.sqlite3)")
    parser.add_argument("--small", action="store_true", help="Use a low-volume fixture with the same dates and campaign")
    args = parser.parse_args()
    started = time.perf_counter()
    path = build_database(args.db, small=args.small)
    with sqlite3.connect(path) as connection:
        count = connection.execute("SELECT COUNT(*) FROM fact_order_item").fetchone()[0]
        rejected = connection.execute("SELECT SUM(rejected_rows) FROM etl_audit").fetchone()[0]
    print(f"Built {path} in {time.perf_counter() - started:.1f}s")
    print(f"{count:,} accepted sales lines; {rejected:,} rejected source rows; currency CAD; through {SNAPSHOT}.")


if __name__ == "__main__":
    main()
