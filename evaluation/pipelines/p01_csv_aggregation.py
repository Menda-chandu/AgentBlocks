"""Pipeline 1: CSV weather data aggregation."""
import pandas as pd

df = pd.read_csv("data/weather.csv")
avg_temp = df["temperature"].mean()
max_humidity = df["humidity"].max()
print(f"Avg temp: {avg_temp}, Max humidity: {max_humidity}")
