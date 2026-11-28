CREATE INDEX idx_order_day ON fact_order(sale_date);
CREATE INDEX idx_item_order ON fact_order_item(order_id);
CREATE INDEX idx_item_product ON fact_order_item(product_id);
CREATE INDEX idx_return_item ON fact_return(item_id);

CREATE TABLE mart_product_day (
    sale_date TEXT NOT NULL, product_id TEXT NOT NULL REFERENCES dim_product,
    product_name TEXT NOT NULL, category TEXT NOT NULL, units_sold INTEGER NOT NULL,
    sales_cents INTEGER NOT NULL, cogs_cents INTEGER NOT NULL, refund_cents INTEGER NOT NULL,
    recovered_cost_cents INTEGER NOT NULL, handling_cents INTEGER NOT NULL,
    PRIMARY KEY (sale_date, product_id)
) WITHOUT ROWID;

-- Collapse split return events to the sale-line grain before joining to sales.
-- Attribute every observed return to its original sale date; the source snapshot
-- already excludes any return after 2026-11-27.
WITH returned AS (
    SELECT item_id, SUM(refund_cents) AS refund_cents,
           SUM(recovered_cost_cents) AS recovered_cost_cents, SUM(handling_cents) AS handling_cents
    FROM fact_return GROUP BY item_id
)
INSERT INTO mart_product_day
SELECT o.sale_date, p.product_id, p.product_name, p.category, SUM(i.units_sold),
       SUM(i.sales_cents), SUM(i.cogs_cents), SUM(COALESCE(r.refund_cents, 0)),
       SUM(COALESCE(r.recovered_cost_cents, 0)), SUM(COALESCE(r.handling_cents, 0))
FROM fact_order_item AS i
JOIN fact_order AS o ON o.order_id = i.order_id
JOIN dim_product AS p ON p.product_id = i.product_id
LEFT JOIN returned AS r ON r.item_id = i.item_id
GROUP BY o.sale_date, p.product_id;

CREATE INDEX idx_mart_product_day ON mart_product_day(product_id, sale_date);
CREATE INDEX idx_mart_category_day ON mart_product_day(category, sale_date);
