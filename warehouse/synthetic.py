"""Seeded source feeds for a fictional Canadian outdoor retailer."""
import random
from collections import defaultdict
from datetime import date, timedelta

START = date(2025, 1, 1)
SNAPSHOT = date(2026, 11, 27)
SEED = 421027
HERO = "SKU-0042"
CAMPAIGN = date(2026, 11, 1)
PROMO_DAYS = {3, 7, 12, 17, 20, 23}

# All raw fields hold vendor-supplied strings, except the local row ID and version.
SOURCES = {
    "customers": ("customer_id", "province", "segment"),
    "products": ("product_id", "product_name", "category", "list_price_cents", "unit_cost_cents"),
    "warehouses": ("warehouse_id", "city", "province"),
    "orders": ("order_id", "sale_date", "customer_id", "warehouse_id", "channel"),
    "order_items": ("item_id", "order_id", "product_id", "quantity", "unit_price_cents", "discount_bps"),
    "returns": ("return_id", "item_id", "return_date", "quantity", "refund_cents", "disposition", "handling_cents"),
}
CATALOGUE = {
    "Apparel": ("Rain Shell", "Fleece Pullover", "Trail Trousers", "Base Layer"),
    "Footwear": ("Hiking Boot", "Trail Runner", "Camp Slipper", "Trek Sandal"),
    "Packs": ("Daypack", "Hip Pack", "Dry Sack", "Travel Pack"),
    "Shelter": ("Hiking Tent", "Bivy Bag", "Camp Tarp", "Sleeping Pad"),
    "Accessories": ("Signal Mirror", "Headlamp", "Bottle Sling", "Gear Pouch"),
    "Camp Kitchen": ("Camp Kettle", "Mess Kit", "Thermal Mug", "Water Filter"),
}
RANGES = ("Summit", "Granite", "Northline", "Ridge")
LOCATIONS = (("Vancouver", "BC"), ("Calgary", "AB"), ("Winnipeg", "MB"),
             ("Toronto", "ON"), ("Ottawa", "ON"), ("Montréal", "QC"),
             ("Halifax", "NS"), ("Regina", "SK"))


def net_unit_price(list_cents, discount_bps):
    """Round a discounted unit price half-up to the nearest cent."""
    return (list_cents * (10_000 - discount_bps) + 5_000) // 10_000


class SourceWriter:
    def __init__(self, connection):
        self.connection = connection
        self.buffers = defaultdict(list)
        self.counts = defaultdict(int)
        self.inserts = {}
        for name, fields in SOURCES.items():
            columns = ", ".join(f"{field} TEXT" for field in fields)
            connection.execute(f"CREATE TABLE raw_{name} (raw_row_id INTEGER PRIMARY KEY, source_version INTEGER, {columns})")
            placeholders = ", ".join("?" for _ in range(len(fields) + 1))
            self.inserts[name] = f"INSERT INTO raw_{name} (source_version, {', '.join(fields)}) VALUES ({placeholders})"

    def emit(self, name, *values):
        self.counts[name] += 1
        n = self.counts[name]
        strings = []
        for field, value in zip(SOURCES[name], values, strict=True):
            value = str(value)
            if field.endswith("_id") and n % 17 == 0:
                value = " " + value.lower() + " "
            elif field.endswith("_date") and n % 13 == 0:
                value = value.replace("-", "/")
            elif field in {"channel", "segment", "category", "disposition", "province"} and n % 9 == 0:
                value = " " + value.lower() + " "
            strings.append(value)
        # Older replays can arrive after the corrected version. Each duplicate's
        # value is deliberately stale so a last-arrival-wins loader is detectable.
        replay = n % 97 == 0 or (name == "warehouses" and n == 3)
        self.buffers[name].append((2 if replay else 1, *strings))
        if replay:
            self.buffers[name].append((1, *strings[:-1], "STALE"))
        if len(self.buffers[name]) >= 2000:
            self.flush(name)

    def flush(self, name):
        self.connection.executemany(self.inserts[name], self.buffers[name])
        self.buffers[name].clear()


def generate_sources(connection, small=False):
    rng = random.Random(SEED)
    out = SourceWriter(connection)
    customer_count = 240 if small else 11_000
    for n in range(1, customer_count + 1):
        province = rng.choices(("ON", "QC", "BC", "AB", "MB", "SK", "NS", "NB", "NL", "PE"),
                               (38, 23, 15, 12, 4, 3, 2, 1, 1, 1))[0]
        segment = rng.choices(("Retail", "Member", "Business"), (57, 38, 5))[0]
        out.emit("customers", f"C-{n:05}", province, segment)
    for n, (city, province) in enumerate(LOCATIONS, start=1):
        out.emit("warehouses", f"WH-{n:02}", city, province)
    products = {}
    for i in range(96):
        category = tuple(CATALOGUE)[i % len(CATALOGUE)]
        product_name = RANGES[i // 24] + " " + CATALOGUE[category][i // 6 % 4]
        price = rng.randrange(24, 230) * 100 + 95
        cost = price * rng.randrange(48, 69) // 100
        sku = f"SKU-{i + 1:04}"
        if sku == HERO:
            category, product_name, price, cost = "Accessories", "Trail Beacon Kit", 7900, 4900
        products[sku] = price, cost
        out.emit("products", sku, product_name, category, price, cost)
    skus = tuple(products)
    # Exclude the campaign SKU from the random November basket so the campaign
    # pattern remains reproducible even in the small practice fixture.
    other_skus = tuple(sku for sku in skus if sku != HERO)
    order_seq = item_seq = return_seq = 0

    def emit_order(day, campaign_order=False, promoted=False):
        nonlocal order_seq, item_seq, return_seq
        order_seq += 1
        order_id = f"O-{order_seq:07}"
        warehouse = rng.choices(range(1, 9), (22, 13, 6, 26, 9, 15, 6, 3))[0]
        channel = rng.choices(("Web", "Store", "Marketplace"), (46, 41, 13))[0]
        out.emit("orders", order_id, day, f"C-{rng.randint(1, customer_count):05}", f"WH-{warehouse:02}", channel)
        if campaign_order:
            basket = [HERO]
        else:
            pool = other_skus if day >= CAMPAIGN else skus
            basket = rng.sample(pool, rng.choices((1, 2, 3, 4), (27, 41, 23, 9))[0])
        for sku in basket:
            item_seq += 1
            item_id = f"I-{item_seq:07}"
            price, _ = products[sku]
            if campaign_order:
                units = rng.choice((2, 3, 4)) if promoted else rng.choice((1, 1, 2))
                discount = 2900 if promoted else 0
            else:
                units = rng.choices((1, 2, 3, 4), (72, 21, 6, 1))[0]
                discount = rng.choices((0, 500, 1000, 1500, 2000), (49, 18, 19, 10, 4))[0]
            unit_net = net_unit_price(price, discount)
            out.emit("order_items", item_id, order_id, sku, units, price, discount)
            if promoted:
                # Faulty promotional kits have short return delays and frequently
                # cannot be resold. Multiple claims can reference the same line.
                returning = sum(rng.random() < .50 for _ in range(units))
            else:
                returning = rng.randint(1, units) if rng.random() < .07 else 0
            if returning == 0:
                continue
            first = 1 if returning > 1 and rng.random() < .45 else returning
            for quantity in (first, returning - first):
                if quantity == 0:
                    continue
                lag = rng.randint(1, 4) if promoted else rng.randint(2, 35)
                returned = day + timedelta(days=lag)
                if returned > SNAPSHOT:
                    continue
                restockable = rng.random() < (.08 if promoted else .83)
                handling = quantity * (rng.randint(550, 800) if promoted else rng.randint(250, 600))
                return_seq += 1
                out.emit("returns", f"R-{return_seq:07}", item_id, returned, quantity, quantity * unit_net,
                         "RESTOCKABLE" if restockable else "DAMAGED", handling)

    for offset in range((SNAPSHOT - START).days + 1):
        day = START + timedelta(days=offset)
        orders = rng.randint(2, 4) if small else rng.randint(78, 106)
        if not small and (day.weekday() >= 5 or day.month in (11, 12)):
            orders += 18
        for _ in range(orders):
            emit_order(day)
        if day >= CAMPAIGN:
            promo = day.day in PROMO_DAYS
            for _ in range(48 if promo else 3):
                emit_order(day, campaign_order=True, promoted=promo)

    # These contract failures are intentionally present in both build sizes.
    out.emit("customers", "C-BAD", "XX", "Retail")
    out.emit("products", "SKU-BAD", "Defective catalog entry", "Accessories", -100, 50)
    out.emit("warehouses", "WH-BAD", "", "ON")
    out.emit("orders", "O-BAD-DATE", "2026-02-30", "C-00001", "WH-01", "Web")
    out.emit("orders", "O-BAD-CUSTOMER", SNAPSHOT, "C-MISSING", "WH-01", "Web")
    out.emit("order_items", "I-BAD-QTY", "O-0000001", HERO, 0, 7900, 0)
    out.emit("order_items", "I-BAD-ORDER", "O-MISSING", HERO, 1, 7900, 0)
    out.emit("order_items", "I-BAD-DISCOUNT", "O-0000001", HERO, 1, 7900, 12000)
    out.emit("returns", "R-BAD-OVER", "I-0000001", SNAPSHOT, 99, 0, "DAMAGED", 0)
    out.emit("returns", "R-BAD-ITEM", "I-NONE", SNAPSHOT, 1, 0, "DAMAGED", 0)
    for name in SOURCES:
        out.flush(name)
