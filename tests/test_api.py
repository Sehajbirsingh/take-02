import sqlite3

import pytest
from fastapi.testclient import TestClient

from api.server import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    path = tmp_path / 'api-fixture.db'
    db = sqlite3.connect(path)
    db.execute('''CREATE TABLE mart_product_day (
        sale_date TEXT, product_id TEXT, product_name TEXT, category TEXT,
        units_sold INTEGER, sales_cents INTEGER, cogs_cents INTEGER, refund_cents INTEGER,
        recovered_cost_cents INTEGER, handling_cents INTEGER)''')
    db.executemany('INSERT INTO mart_product_day VALUES(?,?,?,?,?,?,?,?,?,?)', [
        ('2026-11-01', 'SKU-X', 'Beacon', 'Gear', 1, 1000, 400, 0, 0, 0),
        ('2026-11-02', 'SKU-X', 'Beacon', 'Gear', 8, 11000, 9000, 2000, 0, 900),
    ])
    db.commit()
    db.close()
    monkeypatch.setenv('RETAIL_DB_PATH', str(path))
    return TestClient(app)


WINDOW = {'start': '2026-11-01', 'end': '2026-11-27'}


def test_period_margin(client):
    response = client.get('/products/SKU-X/margin', params=WINDOW)
    assert response.status_code == 200, response.text
    body = response.json()
    # Net sales of $100 and a $3 loss coexist with a positive average daily margin.
    assert body['net_sales_cents'] == 10000
    assert body['contribution_cents'] == -300
    assert body['margin_pct'] == -3.0
    assert body['avg_daily_margin_pct'] == 25.0
    assert len(body['daily']) == 2


def test_api_distinguishes_no_sales_from_an_invalid_period(client):
    assert client.get('/products/NO-SALES/margin', params=WINDOW).status_code == 404
    assert client.get('/products/SKU-X/margin', params={**WINDOW, 'end': '2025-01-01'}).status_code == 422


def test_health_reports_an_unavailable_warehouse(tmp_path, monkeypatch):
    path = tmp_path / 'missing.db'
    monkeypatch.setenv('RETAIL_DB_PATH', str(path))
    assert TestClient(app).get('/health').status_code == 503
    assert not path.exists()
