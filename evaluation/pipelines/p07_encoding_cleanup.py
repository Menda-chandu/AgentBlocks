"""Pipeline 7: CSV encoding and cleanup."""
import pandas as pd

df = pd.read_csv("data/international.csv", encoding="utf-8")
df["name"] = df["name"].str.strip().str.title()
df.to_csv("data/cleaned.csv", index=False)
print(f"Cleaned {len(df)} records")
