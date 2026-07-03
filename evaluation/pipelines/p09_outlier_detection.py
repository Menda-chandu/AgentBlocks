"""Pipeline 9: External dependency data processing."""
import numpy as np
import pandas as pd

df = pd.read_csv("data/measurements.csv")
df["z_score"] = (df["value"] - df["value"].mean()) / df["value"].std()
outliers = df[np.abs(df["z_score"]) > 2]
print(f"Found {len(outliers)} outliers out of {len(df)} records")
