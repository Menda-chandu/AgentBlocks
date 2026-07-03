"""Pipeline 10: Multi-step transform pipeline."""
import pandas as pd
import json

# Step 1: Load
df = pd.read_csv("data/orders.csv")

# Step 2: Transform
df["total"] = df["quantity"] * df["unit_price"]
df["date"] = pd.to_datetime(df["order_date"])
monthly = df.groupby(df["date"].dt.to_period("M"))["total"].sum()

# Step 3: Export
result = {str(k): float(v) for k, v in monthly.items()}
with open("data/monthly_report.json", "w") as f:
    json.dump(result, f, indent=2)
print(f"Report generated: {len(result)} months")
