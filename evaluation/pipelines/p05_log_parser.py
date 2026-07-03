"""Pipeline 5: Text file log parser."""
import re
from collections import Counter

with open("data/server.log") as f:
    lines = f.readlines()

errors = [l for l in lines if "ERROR" in l]
codes = [re.search(r"code=(\d+)", l).group(1) for l in errors]
counts = Counter(codes)
print(f"Error distribution: {dict(counts)}")
