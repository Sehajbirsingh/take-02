"""Read product margins from the daily retail mart. All money is in cents."""

import sqlite3
from datetime import date
from pathlib import Path
from statistics import fmean


ADDITIVE_FIELDS = (
    "units_sold",
    "sales_cents",
    "cogs_cents",
    "refund_cents",
    "recovered_cost_cents",
    "handling_cents",
)


def connect(db_path: str | Path) -> sqlite3.Connection:
    """Open an existing warehouse read-only, including paths with URI characters."""
    uri = Path(db_path).expanduser().resolve().as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def list_products(conn: sqlite3.Connection) -> list[dict]:
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute(
        """
        SELECT DISTINCT product_id, product_name, category
        FROM mart_product_day
        ORDER BY product_id
        """
    )
    return [dict(row) for row in rows]


def _metrics(amounts: dict) -> dict:
    sales = amounts["sales_cents"]
    gross_profit = sales - amounts["cogs_cents"]
    net_sales = sales - amounts["refund_cents"]
    contribution = (
        gross_profit - amounts["refund_cents"]
        + amounts["recovered_cost_cents"] - amounts["handling_cents"]
    )
    return {
        "net_sales_cents": net_sales,
        "gross_profit_cents": gross_profit,
        "contribution_cents": contribution,
        "gross_margin_pct": 100 * gross_profit / sales if sales else None,
        "margin_pct": 100 * contribution / net_sales if net_sales else None,
    }


def product_margin(
    conn: sqlite3.Connection, start: date, end: date, product_id: str
) -> dict | None:
    """Compute period rates from totals over inclusive dates; return None for no rows."""
    cursor = conn.cursor()
    cursor.row_factory = sqlite3.Row
    rows = cursor.execute(
        """
        SELECT sale_date, product_id, product_name, category, units_sold, sales_cents,
               cogs_cents, refund_cents, recovered_cost_cents, handling_cents
        FROM mart_product_day
        WHERE product_id = ? AND sale_date BETWEEN ? AND ?
        ORDER BY sale_date
        """,
        (product_id, start.isoformat(), end.isoformat()),
    ).fetchall()
    if not rows:
        return None

    daily = []
    totals = dict.fromkeys(ADDITIVE_FIELDS, 0)
    for row in rows:
        amounts = {field: row[field] for field in ADDITIVE_FIELDS}
        for field, value in amounts.items():
            totals[field] += value
        daily.append({"sale_date": row["sale_date"], **amounts, **_metrics(amounts)})

    daily_rates = [day["margin_pct"] for day in daily if day["margin_pct"] is not None]
    return {
        "product_id": product_id,
        "product_name": rows[-1]["product_name"],
        "category": rows[-1]["category"],
        **totals,
        **_metrics(totals),
        "avg_daily_margin_pct": fmean(daily_rates) if daily_rates else None,
        "daily": daily,
    }
