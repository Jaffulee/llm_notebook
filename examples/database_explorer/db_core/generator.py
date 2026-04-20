import json
import random
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import duckdb
from faker import Faker

from examples.database_explorer.db_core.config import DATA_DIR, SEED_CONFIG_PATH, db_path


SEGMENTS = ["Enterprise", "Mid-Market", "Small Business", "Consumer"]
REGIONS = ["North", "South", "East", "West", "Central"]
CATEGORIES = ["Hardware", "Software", "Services", "Training", "Support"]
FIRST_NAMES = ["Alex", "Bailey", "Casey", "Devon", "Elliot", "Finley", "Gray", "Harper"]
LAST_NAMES = ["Adams", "Brooks", "Chen", "Diaz", "Evans", "Foster", "Green", "Hughes"]


def load_seed_config(path: Path = SEED_CONFIG_PATH) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def generate_demo_db(output_path: Path | None = None, config: dict[str, Any] | None = None) -> Path:
    config = config or load_seed_config()
    output_path = output_path or db_path()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    rng = random.Random(int(config["seed"]))
    fake = Faker()
    Faker.seed(int(config["seed"]))
    with duckdb.connect(str(output_path)) as connection:
        _create_schema(connection)
        _insert_lookup_data(connection)
        _insert_customers(connection, rng, fake, int(config["customers"]))
        _insert_products(connection, rng, int(config["products"]))
        _insert_orders(connection, rng, int(config["orders"]), float(config["refund_rate"]))
    return output_path


def ensure_demo_db(path: Path | None = None) -> Path:
    target = path or db_path()
    if not target.exists():
        generate_demo_db(target)
    return target


def _create_schema(connection: duckdb.DuckDBPyConnection) -> None:
    schema = """
        CREATE TABLE customer_segments (
            segment_id INTEGER PRIMARY KEY,
            segment_name TEXT NOT NULL
        );
        CREATE TABLE regions (
            region_id INTEGER PRIMARY KEY,
            region_name TEXT NOT NULL
        );
        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY,
            customer_name TEXT NOT NULL,
            email TEXT NOT NULL,
            segment_id INTEGER NOT NULL,
            region_id INTEGER NOT NULL,
            signup_date DATE NOT NULL,
            FOREIGN KEY(segment_id) REFERENCES customer_segments(segment_id),
            FOREIGN KEY(region_id) REFERENCES regions(region_id)
        );
        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY,
            product_name TEXT NOT NULL,
            category TEXT NOT NULL
        );
        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY,
            customer_id INTEGER NOT NULL,
            order_date DATE NOT NULL,
            FOREIGN KEY(customer_id) REFERENCES customers(customer_id)
        );
        CREATE TABLE order_items (
            order_item_id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            product_id INTEGER NOT NULL,
            quantity INTEGER NOT NULL,
            unit_price REAL NOT NULL,
            revenue REAL NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(order_id),
            FOREIGN KEY(product_id) REFERENCES products(product_id)
        );
        CREATE TABLE refunds (
            refund_id INTEGER PRIMARY KEY,
            order_id INTEGER NOT NULL,
            refund_date DATE NOT NULL,
            refund_amount REAL NOT NULL,
            FOREIGN KEY(order_id) REFERENCES orders(order_id)
        );
        """
    for statement in schema.split(";"):
        if statement.strip():
            connection.execute(statement)


def _insert_lookup_data(connection: duckdb.DuckDBPyConnection) -> None:
    connection.executemany(
        "INSERT INTO customer_segments(segment_id, segment_name) VALUES (?, ?)",
        [(index + 1, name) for index, name in enumerate(SEGMENTS)],
    )
    connection.executemany(
        "INSERT INTO regions(region_id, region_name) VALUES (?, ?)",
        [(index + 1, name) for index, name in enumerate(REGIONS)],
    )


def _insert_customers(
    connection: duckdb.DuckDBPyConnection, rng: random.Random, fake: Faker, count: int
) -> None:
    rows = []
    start = date(2023, 1, 1)
    for customer_id in range(1, count + 1):
        first = fake.first_name()
        last = fake.last_name()
        rows.append(
            (
                customer_id,
                f"{first} {last} {customer_id}",
                f"customer{customer_id}@example.test",
                rng.randint(1, len(SEGMENTS)),
                rng.randint(1, len(REGIONS)),
                (start + timedelta(days=rng.randint(0, 730))).isoformat(),
            )
        )
    connection.executemany(
        """
        INSERT INTO customers(customer_id, customer_name, email, segment_id, region_id, signup_date)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _insert_products(connection: duckdb.DuckDBPyConnection, rng: random.Random, count: int) -> None:
    rows = []
    for product_id in range(1, count + 1):
        category = rng.choice(CATEGORIES)
        rows.append((product_id, f"{category} Product {product_id}", category))
    connection.executemany(
        "INSERT INTO products(product_id, product_name, category) VALUES (?, ?, ?)",
        rows,
    )


def _insert_orders(connection: duckdb.DuckDBPyConnection, rng: random.Random, count: int, refund_rate: float) -> None:
    customers = [row[0] for row in connection.execute("SELECT customer_id FROM customers").fetchall()]
    products = [row[0] for row in connection.execute("SELECT product_id FROM products").fetchall()]
    order_start = date(2025, 1, 1)
    item_id = 1
    refund_id = 1
    for order_id in range(1, count + 1):
        customer_id = rng.choice(customers)
        order_date = order_start + timedelta(days=rng.randint(0, 450))
        connection.execute(
            "INSERT INTO orders(order_id, customer_id, order_date) VALUES (?, ?, ?)",
            (order_id, customer_id, order_date.isoformat()),
        )
        order_total = 0.0
        for _ in range(rng.randint(1, 4)):
            product_id = rng.choice(products)
            quantity = rng.randint(1, 8)
            unit_price = round(rng.uniform(12, 500), 2)
            revenue = round(quantity * unit_price, 2)
            order_total += revenue
            connection.execute(
                """
                INSERT INTO order_items(order_item_id, order_id, product_id, quantity, unit_price, revenue)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (item_id, order_id, product_id, quantity, unit_price, revenue),
            )
            item_id += 1
        if rng.random() < refund_rate:
            refund_amount = round(order_total * rng.uniform(0.1, 0.8), 2)
            refund_date = order_date + timedelta(days=rng.randint(1, 45))
            connection.execute(
                "INSERT INTO refunds(refund_id, order_id, refund_date, refund_amount) VALUES (?, ?, ?, ?)",
                (refund_id, order_id, refund_date.isoformat(), refund_amount),
            )
            refund_id += 1


if __name__ == "__main__":
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    print(generate_demo_db())
