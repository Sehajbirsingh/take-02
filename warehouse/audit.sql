-- From the project root, run sqlite3 -header -column data/retail.sqlite3 < warehouse/audit.sql
-- These queries inspect the built warehouse. All money columns are integer CAD cents.

-- Compare source rows against the accepted, superseded, and quarantined counts.
SELECT source_table, raw_rows, accepted_rows, duplicate_rows, rejected_rows,
       raw_rows - accepted_rows - duplicate_rows - rejected_rows AS unexplained_rows
FROM etl_audit ORDER BY source_table;

-- Follow a source row into quarantine. Each (source_table, raw_row_id) identifies
-- the unchanged source payload; this example shows both the reason and quantity.
SELECT r.business_key, r.reason, s.quantity, s.order_id, s.discount_bps
FROM etl_rejects AS r JOIN raw_order_items AS s ON s.raw_row_id = r.raw_row_id
WHERE r.source_table = 'raw_order_items' ORDER BY r.business_key;

-- Show an out-of-order replay. The dimension uses the highest source version.
SELECT raw_row_id, source_version, warehouse_id, province
FROM raw_warehouses WHERE UPPER(TRIM(warehouse_id)) = 'WH-03' ORDER BY raw_row_id;
SELECT * FROM dim_warehouse WHERE warehouse_id = 'WH-03';

-- Identify sale lines with multiple return events before joining sales to returns.
SELECT i.item_id, i.units_sold, COUNT(*) AS events, SUM(r.units_returned) AS returned,
       SUM(r.refund_cents) AS refunded_cents
FROM fact_return AS r JOIN fact_order_item AS i USING (item_id)
GROUP BY i.item_id HAVING COUNT(*) > 1 ORDER BY i.item_id LIMIT 5;

-- Inspect the campaign weight and its return costs day by day.
WITH day AS (
    SELECT sale_date, units_sold, sales_cents, sales_cents-refund_cents AS net_revenue_cents,
           sales_cents-cogs_cents AS sale_profit_cents,
           sales_cents-cogs_cents-refund_cents+recovered_cost_cents-handling_cents AS contribution_cents
    FROM mart_product_day
    WHERE product_id = 'SKU-0042' AND sale_date BETWEEN '2026-11-01' AND '2026-11-27'
)
SELECT sale_date, units_sold, sales_cents, net_revenue_cents, sale_profit_cents, contribution_cents,
       ROUND(100.0 * contribution_cents / NULLIF(net_revenue_cents, 0), 2) AS net_margin_pct
FROM day ORDER BY sale_date;
