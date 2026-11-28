"""Normalize source fields, resolve revisions, validate relationships, and quarantine failures."""
from collections import Counter
from datetime import date

from .synthetic import SNAPSHOT, SOURCES, START, net_unit_price

PROVINCES = {"AB", "BC", "MB", "NB", "NL", "NS", "NT", "NU", "ON", "PE", "QC", "SK", "YT"}


def required(value, field):
    if value is None or not value.strip():
        raise ValueError(f"missing {field}")
    return value.strip()


def label(value, field):
    return required(value, field).upper()


def number(row, field, minimum=0, maximum=None):
    try:
        value = int(row[field])
    except (ValueError, TypeError):
        raise ValueError(f"invalid integer in {field}") from None
    if value < minimum or (maximum is not None and value > maximum):
        raise ValueError(f"{field} outside allowed range")
    return value


def calendar_date(value, field):
    try:
        day = date.fromisoformat(required(value, field).replace("/", "-"))
    except ValueError:
        raise ValueError(f"invalid {field}") from None
    if not START <= day <= SNAPSHOT:
        raise ValueError(f"{field} outside snapshot")
    return day.isoformat()


def province(row):
    value = label(row["province"], "province")
    if value not in PROVINCES:
        raise ValueError("unknown province")
    return value


def choice(row, field, options):
    value = required(row[field], field).title()
    if value not in options:
        raise ValueError(f"unknown {field}")
    return value


class Cleaner:
    def __init__(self):
        self.customer_ids = set()
        self.product_costs = {}
        self.warehouse_ids = set()
        self.order_days = {}
        self.lines = {}
        self.units_returned = Counter()

    def customers(self, row, key):
        values = key, province(row), choice(row, "segment", {"Retail", "Member", "Business"})
        self.customer_ids.add(key)
        return values

    def products(self, row, key):
        name = required(row["product_name"], "product_name")
        category = required(row["category"], "category").title()
        price = number(row, "list_price_cents", 1)
        cost = number(row, "unit_cost_cents", 0)
        self.product_costs[key] = cost
        return key, name, category, price, cost

    def warehouses(self, row, key):
        values = key, required(row["city"], "city"), province(row)
        self.warehouse_ids.add(key)
        return values

    def orders(self, row, key):
        day = calendar_date(row["sale_date"], "sale_date")
        customer = label(row["customer_id"], "customer_id")
        warehouse = label(row["warehouse_id"], "warehouse_id")
        if customer not in self.customer_ids:
            raise ValueError("unknown customer_id")
        if warehouse not in self.warehouse_ids:
            raise ValueError("unknown warehouse_id")
        channel = choice(row, "channel", {"Web", "Store", "Marketplace"})
        self.order_days[key] = day
        return key, day, customer, warehouse, channel

    def order_items(self, row, key):
        order = label(row["order_id"], "order_id")
        sku = label(row["product_id"], "product_id")
        if order not in self.order_days:
            raise ValueError("unknown order_id")
        if sku not in self.product_costs:
            raise ValueError("unknown product_id")
        qty = number(row, "quantity", 1)
        price = number(row, "unit_price_cents", 1)
        discount = number(row, "discount_bps", 0, 10_000)
        unit_net = net_unit_price(price, discount)
        cost = self.product_costs[sku]
        self.lines[key] = self.order_days[order], qty, unit_net, cost
        return key, order, sku, qty, price, discount, unit_net, cost, qty * unit_net, qty * cost

    def returns(self, row, key):
        item = label(row["item_id"], "item_id")
        if item not in self.lines:
            raise ValueError("unknown item_id")
        sale_date, sold, unit_net, unit_cost = self.lines[item]
        day = calendar_date(row["return_date"], "return_date")
        if day < sale_date:
            raise ValueError("return_date precedes sale_date")
        qty = number(row, "quantity", 1)
        if self.units_returned[item] + qty > sold:
            raise ValueError("cumulative returned quantity exceeds units sold")
        refund = number(row, "refund_cents", 0, unit_net * qty)
        handling = number(row, "handling_cents")
        disposition = label(row["disposition"], "disposition")
        if disposition not in {"RESTOCKABLE", "DAMAGED"}:
            raise ValueError("unknown disposition")
        recovered = qty * unit_cost if disposition == "RESTOCKABLE" else 0
        self.units_returned[item] += qty
        return key, item, day, qty, disposition, refund, recovered, handling


TARGETS = {
    "customers": ("dim_customer", 3),
    "products": ("dim_product", 5),
    "warehouses": ("dim_warehouse", 3),
    "orders": ("fact_order", 5),
    "order_items": ("fact_order_item", 10),
    "returns": ("fact_return", 8),
}


def load_clean_tables(connection):
    cleaner = Cleaner()
    for source, (target, columns) in TARGETS.items():
        table = "raw_" + source
        key_field = SOURCES[source][0]
        # Suppliers issue revisions under a stable ID, sometimes with changed
        # casing/whitespace. Highest version wins; local arrival ID breaks ties.
        winners = connection.execute(f"""
            SELECT * FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY UPPER(TRIM({key_field}))
                    ORDER BY source_version DESC, raw_row_id DESC
                ) AS rank_in_key FROM {table}
            ) WHERE rank_in_key = 1 ORDER BY UPPER(TRIM({key_field}))
        """)
        insert = f"INSERT INTO {target} VALUES ({', '.join('?' for _ in range(columns))})"
        clean = getattr(cleaner, source)
        good = bad = 0
        batch = []
        for row in winners:
            key = (row[key_field] or "").strip().upper()
            try:
                if not key:
                    raise ValueError(f"missing {key_field}")
                values = clean(row, key)
            except ValueError as exc:
                bad += 1
                connection.execute("INSERT INTO etl_rejects VALUES (?, ?, ?, ?)",
                                   (table, row["raw_row_id"], key, str(exc)))
                continue
            good += 1
            batch.append(values)
            if len(batch) == 2000:
                connection.executemany(insert, batch)
                batch.clear()
        connection.executemany(insert, batch)
        raw_count = connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        connection.execute("INSERT INTO etl_audit VALUES (?, ?, ?, ?, ?)",
                           (table, raw_count, good, raw_count - good - bad, bad))
