"""Pipeline 2: JSON API response processing."""
import json

with open("data/api_response.json") as f:
    data = json.load(f)

records = data["results"]
names = [r["name"] for r in records]
print(f"Processed {len(names)} records")
