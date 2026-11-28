import os
from datetime import date
from urllib.parse import quote

import pandas as pd
import requests
import streamlit as st


API_URL = os.getenv("RETAIL_API_URL", "http://127.0.0.1:8765").rstrip("/")


def read_api(path, params=None):
    try:
        response = requests.get(f"{API_URL}{path}", params=params, timeout=(2, 8))
        response.raise_for_status()
        return response.json()
    except requests.HTTPError as exc:
        try:
            detail = exc.response.json().get("detail")
        except (ValueError, AttributeError):
            detail = None
        if exc.response.status_code == 404 and detail == "Not Found":
            st.info(f"The API route {path} is unavailable.")
        elif exc.response.status_code == 404 and path.endswith("/margin"):
            st.info("No sales for this product in the selected period. Try another product or period.")
        elif isinstance(detail, str):
            st.error(detail)
        else:
            st.error(f"The API returned HTTP {exc.response.status_code} for {path}.")
    except requests.exceptions.JSONDecodeError:
        st.error("The API returned an unreadable response.")
    except requests.RequestException:
        st.error(f"Could not reach the retail API at {API_URL}. Start the API and retry.")
    st.button("Retry")
    st.stop()


def money(cents):
    if cents is None:
        return "—"
    sign = "−" if cents < 0 else ""
    return f"{sign}${abs(cents) / 100:,.2f}"


def pct(value):
    return "—" if value is None else f"{value:,.2f}%"


def ledger(report):
    items = [
        ("Sales before refunds", "sales_cents", 1),
        ("Less refunds", "refund_cents", -1),
        ("Net sales", "net_sales_cents", 1),
        ("Less cost of goods sold", "cogs_cents", -1),
        ("Add recovered inventory cost", "recovered_cost_cents", 1),
        ("Less return handling", "handling_cents", -1),
        ("Contribution", "contribution_cents", 1),
    ]
    rows = []
    for label, key, sign in items:
        subtotal = ' class="subtotal"' if key in {"net_sales_cents", "contribution_cents"} else ""
        rows.append(f'<tr{subtotal}><th scope="row">{label}</th><td>{money(report[key] * sign)}</td></tr>')
    st.markdown(
        '<table class="margin-ledger" aria-label="Sales to contribution in Canadian dollars"><tbody>'
        + "".join(rows) + "</tbody></table>",
        unsafe_allow_html=True,
    )


def trend(frame):
    measures = ["Net sales", "Contribution"]
    long = frame.melt(id_vars="Sale date", value_vars=measures, var_name="Measure", value_name="Amount")
    st.vega_lite_chart(long, {
        "height": 215,
        "mark": {"type": "line", "point": {"filled": True, "size": 38}},
        "encoding": {
            "x": {"field": "Sale date", "type": "temporal", "title": None,
                  "axis": {"format": "%b %d", "tickCount": 5, "labelAngle": 0}},
            "y": {"field": "Amount", "type": "quantitative", "title": "CAD",
                  "scale": {"zero": True}, "axis": {"format": "$~s", "tickCount": 5}},
            "color": {"field": "Measure", "type": "nominal",
                      "scale": {"domain": measures, "range": ["#3573ae", "#b24b1b"]},
                      "legend": {"title": None, "orient": "top", "direction": "horizontal"}},
            "strokeDash": {"field": "Measure", "type": "nominal", "legend": None,
                           "scale": {"domain": measures, "range": [[1, 0], [5, 3]]}},
            "tooltip": [{"field": "Sale date", "type": "temporal", "format": "%b %d, %Y"},
                        {"field": "Measure"}, {"field": "Amount", "type": "quantitative", "format": "$,.2f"}],
        },
        "config": {"view": {"stroke": None}},
    })


st.set_page_config(page_title="Product margin", layout="wide")
st.markdown("""
<style>
.block-container {max-width: 76rem; padding-top: 3.7rem;}
.margin-ledger {width: 100%; border-collapse: collapse; font-variant-numeric: tabular-nums;}
.margin-ledger th, .margin-ledger td {padding: .42rem .1rem; border: 0; border-bottom: 1px solid #89949d55;}
.margin-ledger th {text-align: left; font-weight: normal;}
.margin-ledger td {text-align: right; white-space: nowrap;}
.margin-ledger .subtotal th, .margin-ledger .subtotal td {font-weight: 700;}
</style>
""", unsafe_allow_html=True)
st.title("Product margin")
st.caption("Sales, returns and contribution by product · Canadian dollars")

health = read_api("/health")
snapshot = date.fromisoformat(health.get("snapshot", "2026-11-27"))
products = read_api("/products")
if not products:
    st.info("The catalogue is empty. Load the warehouse data and refresh.")
    st.button("Refresh")
    st.stop()

catalogue = {product["product_id"]: product for product in products}
ids = list(catalogue)
product_filter, date_filter = st.columns([3, 2])
product_id = product_filter.selectbox(
    "Product", ids, index=ids.index("SKU-0042") if "SKU-0042" in ids else 0,
    format_func=lambda key: f"{catalogue[key]['product_name']} · {key}",
)
period = date_filter.date_input(
    "Sale dates", (date(2026, 11, 1), date(2026, 11, 27)),
    min_value=date(2025, 1, 1), max_value=snapshot, format="YYYY-MM-DD",
)
if len(period) != 2:
    st.info("Choose an end date to see the period totals.")
    st.stop()

report = read_api(
    f"/products/{quote(product_id, safe='')}/margin",
    {"start": period[0].isoformat(), "end": period[1].isoformat()},
)
if not report.get("daily"):
    st.info("No sales for this product in the selected period.")
    st.stop()

st.caption(f"{catalogue[product_id]['category']}  ·  {report['units_sold']:,} units sold in the period")
# demo:metrics:start
# Add the three margin cards here.
# demo:metrics:end

daily = pd.DataFrame(report["daily"]).sort_values("sale_date")
daily_display = pd.DataFrame({
    "Sale date": pd.to_datetime(daily["sale_date"]),
    "Units sold": daily["units_sold"],
    "Net sales": daily["net_sales_cents"] / 100,
    "Contribution": daily["contribution_cents"] / 100,
    "Daily margin": daily["margin_pct"],
})
chart_column, ledger_column = st.columns([3, 2], gap="large")
with chart_column:
    st.subheader("Daily performance")
    trend(daily_display)
    st.caption(f"Returns recorded through {snapshot:%b %d, %Y} are attributed to the original sale date.")
with ledger_column:
    st.subheader("Sales to contribution")
    ledger(report)

with st.expander("Margin calculations and daily detail"):
    formula = (
        f"Gross margin uses gross profit ({money(report['gross_profit_cents'])}) divided by sales after "
        f"discounts and before refunds ({money(report['sales_cents'])}). Return-adjusted margin uses "
        f"contribution ({money(report['contribution_cents'])}) divided by net sales ({money(report['net_sales_cents'])})."
    )
    st.markdown(formula.replace("$", r"\$"))
    st.write(
        f"The simple average of daily margin rates is {pct(report['avg_daily_margin_pct'])}. "
        f"Dividing the period totals gives {pct(report['margin_pct'])}."
    )
    st.dataframe(
        daily_display, hide_index=True,
        column_config={
            "Sale date": st.column_config.DateColumn(format="YYYY-MM-DD"),
            "Net sales": st.column_config.NumberColumn(format="$%.2f"),
            "Contribution": st.column_config.NumberColumn(format="$%.2f"),
            "Daily margin": st.column_config.NumberColumn(format="%.2f%%"),
        },
    )
