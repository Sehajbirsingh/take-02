from __future__ import annotations

import os
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel

from warehouse.analytics import connect, list_products, product_margin

ROOT = Path(__file__).resolve().parents[1]
FIRST_SALE = date(2025, 1, 1)
SNAPSHOT = date(2026, 11, 27)
app = FastAPI(title="Retail Margin API", version="1.0", description="Sale-cohort reporting in CAD. Returns are known through 2026-11-27.")


class Product(BaseModel):
    product_id: str
    product_name: str
    category: str


class DailyMargin(BaseModel):
    sale_date: date
    units_sold: int
    sales_cents: int
    cogs_cents: int
    refund_cents: int
    recovered_cost_cents: int
    handling_cents: int
    gross_profit_cents: int
    gross_margin_pct: float | None
    net_sales_cents: int
    contribution_cents: int
    margin_pct: float | None


class MarginReport(Product):
    units_sold: int
    sales_cents: int
    cogs_cents: int
    refund_cents: int
    recovered_cost_cents: int
    handling_cents: int
    net_sales_cents: int
    gross_profit_cents: int
    contribution_cents: int
    gross_margin_pct: float | None
    margin_pct: float | None
    avg_daily_margin_pct: float | None
    daily: list[DailyMargin]


@dataclass(frozen=True)
class ReportWindow:
    start: date
    end: date


def report_window(start: date, end: date) -> ReportWindow:
    if not FIRST_SALE <= start <= end <= SNAPSHOT:
        raise HTTPException(422, f"Choose an ordered date range within {FIRST_SALE} and {SNAPSHOT}.")
    return ReportWindow(start, end)


@contextmanager
def warehouse() -> Iterator[sqlite3.Connection]:
    path = Path(os.getenv("RETAIL_DB_PATH", str(ROOT / "data" / "retail.sqlite3")))
    try:
        with closing(connect(path)) as connection:
            yield connection
    except sqlite3.OperationalError as exc:
        raise HTTPException(503, "Warehouse unavailable. Check the database path and run the warehouse build.") from exc


@app.get("/health")
def health() -> dict[str, str]:
    with warehouse() as db:
        db.execute("SELECT 1 FROM mart_product_day LIMIT 1").fetchone()
    return {"status": "ok", "snapshot": SNAPSHOT.isoformat(), "currency": "CAD"}


@app.get("/products", response_model=list[Product])
def products() -> list[dict]:
    with warehouse() as db:
        return list_products(db)


@app.get("/products/{product_id}/margin")
def margin(product_id: str, window: ReportWindow = Depends(report_window)):
    with warehouse() as db:
        result = product_margin(db, window.start, window.end, product_id)
    return result or {}