"""Pipeline 3: Multi-file CSV merge."""
import pandas as pd
import glob

files = glob.glob("data/sales_*.csv")
frames = [pd.read_csv(f) for f in files]
merged = pd.concat(frames, ignore_index=True)
total = merged["amount"].sum()
print(f"Total sales: {total}")
