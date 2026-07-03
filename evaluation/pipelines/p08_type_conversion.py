"""Pipeline 8: Data type conversion pipeline."""
import pandas as pd

df = pd.read_csv("data/sensors.csv")
df["timestamp"] = pd.to_datetime(df["timestamp"])
df["reading"] = pd.to_numeric(df["reading"])
daily = df.resample("D", on="timestamp")["reading"].mean()
print(f"Daily averages:\n{daily}")
