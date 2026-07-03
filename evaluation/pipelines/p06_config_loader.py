"""Pipeline 6: YAML config loader and validator."""
import yaml

with open("data/config.yaml") as f:
    config = yaml.safe_load(f)

db_host = config["database"]["host"]
db_port = config["database"]["port"]
assert isinstance(db_port, int), "Port must be integer"
print(f"Connecting to {db_host}:{db_port}")
