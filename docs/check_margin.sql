-- Same sale cohort as the default dashboard. Monetary fields are stored in cents.
WITH daily AS (
    SELECT sale_date,
           sales_cents - refund_cents AS net_sales,
           sales_cents - cogs_cents - refund_cents + recovered_cost_cents - handling_cents AS contribution
    FROM mart_product_day
    WHERE product_id = 'SKU-0042' AND sale_date BETWEEN '2026-11-01' AND '2026-11-27'
)
SELECT COUNT(*) AS selling_days,
       ROUND(SUM(net_sales) / 100.0, 2) AS net_sales_cad,
       ROUND(SUM(contribution) / 100.0, 2) AS contribution_cad,
       ROUND(AVG(100.0 * contribution / NULLIF(net_sales, 0)), 2) AS avg_day_pct,
       ROUND(100.0 * SUM(contribution) / NULLIF(SUM(net_sales), 0), 2) AS period_pct
FROM daily;
