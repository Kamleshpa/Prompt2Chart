import csv
import random
from datetime import datetime, timedelta
from pathlib import Path


def ensure_sample_csv(path: Path):
    path = Path(path)
    if path.exists():
        return

    path.parent.mkdir(parents=True, exist_ok=True)

    headers = [
        "ticket_id",
        "customer_id",
        "purchase_date",
        "departure_date",
        "origin_city",
        "destination_city",
        "destination_state",
        "destination_country",
        "ticket_price",
        "airline",
    ]

    random.seed(42)
    now = datetime.utcnow().date()
    destinations = [
        ("Honolulu", "Hawaii", "USA"),
        ("Maui", "Hawaii", "USA"),
        ("Los Angeles", "California", "USA"),
        ("Seattle", "Washington", "USA"),
        ("Austin", "Texas", "USA"),
    ]
    origins = ["New York", "Chicago", "Denver", "Boston", "Phoenix"]
    airlines = ["SkyJet", "Oceanic Air", "CloudNine", "Pacific Wings"]

    rows = []
    ticket_counter = 1
    customer_pool = [f"CUST-{i:04d}" for i in range(1, 401)]
    for month_offset in range(0, 18):
        month_start = (now.replace(day=1) - timedelta(days=month_offset * 30)).replace(day=1)
        for _ in range(120):
            destination = random.choices(
                population=destinations,
                weights=[0.35, 0.15, 0.2, 0.15, 0.15],
                k=1,
            )[0]
            purchase_day = random.randint(1, 27)
            purchase_date = month_start.replace(day=purchase_day)
            departure_date = purchase_date + timedelta(days=random.randint(1, 45))

            rows.append(
                {
                    "ticket_id": f"TKT-{ticket_counter:06d}",
                    "customer_id": random.choice(customer_pool),
                    "purchase_date": purchase_date.isoformat(),
                    "departure_date": departure_date.isoformat(),
                    "origin_city": random.choice(origins),
                    "destination_city": destination[0],
                    "destination_state": destination[1],
                    "destination_country": destination[2],
                    "ticket_price": f"{random.randint(120, 1450)}",
                    "airline": random.choice(airlines),
                }
            )
            ticket_counter += 1

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def ensure_sample_sales_csv(path: Path):
    path = Path(path)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)

    headers = [
        "order_id",
        "order_date",
        "store_region",
        "category",
        "product_name",
        "units_sold",
        "unit_price",
        "discount",
        "gross_sales",
    ]
    random.seed(7)
    now = datetime.utcnow().date()
    categories = ["Electronics", "Apparel", "Grocery", "Home", "Beauty"]
    regions = ["West", "East", "South", "North"]
    products = ["Widget A", "Widget B", "Widget C", "Widget D", "Widget E"]

    rows = []
    for day_offset in range(0, 380):
        day = now - timedelta(days=day_offset)
        for _ in range(random.randint(4, 10)):
            units = random.randint(1, 15)
            price = random.choice([12.5, 19.0, 24.0, 35.0, 80.0, 120.0, 200.0])
            discount = random.choice([0.0, 0.05, 0.1, 0.15])
            gross = round(units * price * (1 - discount), 2)
            rows.append(
                {
                    "order_id": f"ORD-{day.strftime('%Y%m%d')}-{random.randint(1000,9999)}",
                    "order_date": day.isoformat(),
                    "store_region": random.choice(regions),
                    "category": random.choice(categories),
                    "product_name": random.choice(products),
                    "units_sold": str(units),
                    "unit_price": f"{price}",
                    "discount": f"{discount}",
                    "gross_sales": f"{gross}",
                }
            )

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def ensure_sample_inventory_csv(path: Path):
    path = Path(path)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)

    headers = [
        "sku",
        "snapshot_date",
        "warehouse",
        "category",
        "on_hand_qty",
        "reserved_qty",
        "reorder_point",
        "unit_cost",
    ]
    random.seed(22)
    now = datetime.utcnow().date()
    warehouses = ["WH-A", "WH-B", "WH-C"]
    categories = ["Electronics", "Home", "Toys", "Office"]

    rows = []
    for day_offset in range(0, 120):
        day = now - timedelta(days=day_offset)
        for sku_index in range(1, 81):
            on_hand = random.randint(0, 400)
            reserved = random.randint(0, min(on_hand, 90))
            rows.append(
                {
                    "sku": f"SKU-{sku_index:04d}",
                    "snapshot_date": day.isoformat(),
                    "warehouse": random.choice(warehouses),
                    "category": random.choice(categories),
                    "on_hand_qty": str(on_hand),
                    "reserved_qty": str(reserved),
                    "reorder_point": str(random.randint(20, 120)),
                    "unit_cost": f"{round(random.uniform(4.0, 250.0), 2)}",
                }
            )

    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)


def ensure_sample_datasets(data_dir: Path):
    data_dir = Path(data_dir)
    ensure_sample_csv(data_dir / "flight_tickets.csv")
    ensure_sample_sales_csv(data_dir / "shop_sales.csv")
    ensure_sample_inventory_csv(data_dir / "inventory_snapshot.csv")
