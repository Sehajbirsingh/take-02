PRAGMA user_version = 1;
CREATE TABLE dim_customer (
    customer_id TEXT PRIMARY KEY, province TEXT NOT NULL, segment TEXT NOT NULL
);
CREATE TABLE dim_product (
    product_id TEXT PRIMARY KEY, product_name TEXT NOT NULL, category TEXT NOT NULL,
    list_price_cents INTEGER NOT NULL, unit_cost_cents INTEGER NOT NULL
);
CREATE TABLE dim_warehouse (
    warehouse_id TEXT PRIMARY KEY, city TEXT NOT NULL, province TEXT NOT NULL
);
CREATE TABLE fact_order (
    order_id TEXT PRIMARY KEY, sale_date TEXT NOT NULL,
    customer_id TEXT NOT NULL REFERENCES dim_customer,
    warehouse_id TEXT NOT NULL REFERENCES dim_warehouse, channel TEXT NOT NULL
);
CREATE TABLE fact_order_item (
    item_id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES fact_order,
    product_id TEXT NOT NULL REFERENCES dim_product, units_sold INTEGER NOT NULL,
    unit_price_cents INTEGER NOT NULL, discount_bps INTEGER NOT NULL,
    unit_net_cents INTEGER NOT NULL, unit_cost_cents INTEGER NOT NULL,
    sales_cents INTEGER NOT NULL, cogs_cents INTEGER NOT NULL
);
CREATE TABLE fact_return (
    return_id TEXT PRIMARY KEY, item_id TEXT NOT NULL REFERENCES fact_order_item,
    return_date TEXT NOT NULL, units_returned INTEGER NOT NULL, disposition TEXT NOT NULL,
    refund_cents INTEGER NOT NULL, recovered_cost_cents INTEGER NOT NULL,
    handling_cents INTEGER NOT NULL
);
CREATE TABLE etl_audit (
    source_table TEXT PRIMARY KEY, raw_rows INTEGER NOT NULL, accepted_rows INTEGER NOT NULL,
    duplicate_rows INTEGER NOT NULL, rejected_rows INTEGER NOT NULL,
    CHECK (raw_rows = accepted_rows + duplicate_rows + rejected_rows)
);
CREATE TABLE etl_rejects (
    source_table TEXT NOT NULL, raw_row_id INTEGER NOT NULL, business_key TEXT NOT NULL,
    reason TEXT NOT NULL, PRIMARY KEY (source_table, raw_row_id)
);
CREATE TABLE warehouse_metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
