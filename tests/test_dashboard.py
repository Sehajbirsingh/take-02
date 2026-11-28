"""The period KPI must reconcile with the two amounts a reviewer can see."""
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import requests
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from api.server import app

ROOT = Path(__file__).resolve().parents[1]


def test_displayed_margin_ties_to_dollars(monkeypatch):
    if not (ROOT / 'data/retail.sqlite3').exists():
        pytest.skip('Build the demonstration warehouse to run the full-stack check.')
    monkeypatch.setenv('RETAIL_DB_PATH', str(ROOT / 'data/retail.sqlite3'))
    with TestClient(app) as client:
        def local_get(url, params=None, timeout=None):
            reply = client.get(urlsplit(url).path, params=params)
            response = requests.Response()
            response.status_code, response._content = reply.status_code, reply.content
            response.url = url
            return response

        monkeypatch.setattr(requests, 'get', local_get)
        report = client.get('/products/SKU-0042/margin', params={'start': date(2026, 11, 1), 'end': date(2026, 11, 27)}).json()
        screen = AppTest.from_file(str(ROOT / 'dashboard/app.py')).run(timeout=15)
        assert not screen.exception
        metrics = {card.label: card.value for card in screen.metric}
        expected = 100 * report['contribution_cents'] / report['net_sales_cents']
        assert metrics.get('Return-adjusted margin') == f'{expected:,.2f}%'
