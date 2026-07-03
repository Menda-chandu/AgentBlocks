"""Pipeline 4: Database ETL with SQLite."""
import sqlite3
import pandas as pd

conn = sqlite3.connect("data/warehouse.db")
df = pd.read_sql("SELECT * FROM transactions", conn)
df["total"] = df["quantity"] * df["price"]
df.to_sql("summary", conn, if_exists="replace", index=False)
conn.close()
print(f"Wrote {len(df)} rows to summary table")
