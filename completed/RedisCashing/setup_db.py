"""Create shop.db with 500,000 purchases spread over 10,000 customers."""
import random
import sqlite3

random.seed(42)

with sqlite3.connect("shop.db") as db:
    db.execute("DROP TABLE IF EXISTS purchases")
    db.execute("""
        CREATE TABLE purchases (
            purchase_id INTEGER PRIMARY KEY,
            customer_id INTEGER,
            amount REAL
        )
    """)

    rows = [
        (random.randint(1, 10000), round(random.uniform(5, 500), 2))
        for _ in range(500000)
    ]
    db.executemany(
        "INSERT INTO purchases (customer_id, amount) VALUES (?, ?)", rows
    )
    # Index used by customer lookups (purchase_id is already the primary key).
    db.execute("CREATE INDEX idx_purchases_customer ON purchases(customer_id)")

print("Created 500,000 purchase records.")
