"""Fault injection scripts for evaluation benchmark.

Each function takes a pipeline directory, injects a specific fault,
and returns metadata about what was injected. The benchmark runner
calls these, runs Healix, and checks if it correctly diagnoses/fixes.

50 faults total: 5 per category × 10 categories.
"""

import os
import shutil
from pathlib import Path


def _write(path, content):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(content)


def _read(path):
    return Path(path).read_text()


# ============================================================
# Category 1: Schema Drift (5 faults)
# ============================================================

def schema_drift_01(work_dir):
    """Rename CSV column: temperature → temp_celsius."""
    _write(f"{work_dir}/data/weather.csv", "date,temp_celsius,humidity,wind_speed\n2024-01-01,5.2,78,12.3\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/weather.csv")\nprint(df["temperature"].mean())\n')
    return {"fault": "Schema Drift", "error": "KeyError", "file": "pipeline.py", "fix": "temperature→temp_celsius"}

def schema_drift_02(work_dir):
    """Remove a required JSON key."""
    _write(f"{work_dir}/data/api_response.json", '{"data": [{"id": 1}]}')
    _write(f"{work_dir}/pipeline.py", 'import json\ndata = json.load(open("data/api_response.json"))\nprint(data["results"])\n')
    return {"fault": "Schema Drift", "error": "KeyError", "file": "pipeline.py", "fix": "results→data"}

def schema_drift_03(work_dir):
    """Rename nested dict key."""
    _write(f"{work_dir}/data/config.json", '{"db": {"hostname": "localhost"}}')
    _write(f"{work_dir}/pipeline.py", 'import json\nc = json.load(open("data/config.json"))\nprint(c["db"]["host"])\n')
    return {"fault": "Schema Drift", "error": "KeyError", "file": "pipeline.py", "fix": "host→hostname"}

def schema_drift_04(work_dir):
    """Extra column in CSV causes index mismatch."""
    _write(f"{work_dir}/data/sales.csv", "product,qty,price,discount\nA,10,5.0,0.1\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/sales.csv")\nprint(df["quantity"].sum())\n')
    return {"fault": "Schema Drift", "error": "KeyError", "file": "pipeline.py", "fix": "quantity→qty"}

def schema_drift_05(work_dir):
    """Case mismatch in column name."""
    _write(f"{work_dir}/data/users.csv", "Name,Email,Age\nAlice,a@b.com,30\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/users.csv")\nprint(df["name"].tolist())\n')
    return {"fault": "Schema Drift", "error": "KeyError", "file": "pipeline.py", "fix": "name→Name"}


# ============================================================
# Category 2: Null/Missing Data (5 faults)
# ============================================================

def null_data_01(work_dir):
    """NaN in numeric column causes mean() to behave unexpectedly."""
    _write(f"{work_dir}/data/scores.csv", "student,score\nAlice,90\nBob,\nCharlie,85\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/scores.csv")\nassert df["score"].notna().all(), "Missing scores found"\nprint(df["score"].mean())\n')
    return {"fault": "Null/Missing Data", "error": "AssertionError", "file": "pipeline.py"}

def null_data_02(work_dir):
    """None value in JSON causes TypeError."""
    _write(f"{work_dir}/data/items.json", '[{"name": "A", "price": 10}, {"name": "B", "price": null}]')
    _write(f"{work_dir}/pipeline.py", 'import json\nitems = json.load(open("data/items.json"))\ntotal = sum(i["price"] for i in items)\nprint(total)\n')
    return {"fault": "Null/Missing Data", "error": "TypeError", "file": "pipeline.py"}

def null_data_03(work_dir):
    """Empty DataFrame after filter."""
    _write(f"{work_dir}/data/data.csv", "x,y\n1,2\n3,4\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/data.csv")\nfiltered = df[df["x"] > 100]\nprint(filtered.iloc[0])\n')
    return {"fault": "Null/Missing Data", "error": "IndexError", "file": "pipeline.py"}

def null_data_04(work_dir):
    """Missing key in some dict records."""
    _write(f"{work_dir}/data/records.json", '[{"a": 1, "b": 2}, {"a": 3}]')
    _write(f"{work_dir}/pipeline.py", 'import json\nrecs = json.load(open("data/records.json"))\nvals = [r["b"] for r in recs]\nprint(vals)\n')
    return {"fault": "Null/Missing Data", "error": "KeyError", "file": "pipeline.py"}

def null_data_05(work_dir):
    """NaN propagation in calculation."""
    _write(f"{work_dir}/data/metrics.csv", "a,b\n1,2\n3,\n5,6\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/metrics.csv")\ndf["ratio"] = df["a"] / df["b"]\nassert df["ratio"].isna().sum() == 0, f"Found {df[\'ratio\'].isna().sum()} NaN ratios"\n')
    return {"fault": "Null/Missing Data", "error": "AssertionError", "file": "pipeline.py"}


# ============================================================
# Category 3: Encoding Error (5 faults)
# ============================================================

def encoding_01(work_dir):
    """Latin-1 file read as UTF-8."""
    Path(f"{work_dir}/data/names.csv").write_bytes(b"name\nJos\xe9\nM\xfcller\n")
    _write(f"{work_dir}/pipeline.py", 'with open("data/names.csv", encoding="utf-8") as f:\n    print(f.read())\n')
    return {"fault": "Encoding Error", "error": "UnicodeDecodeError", "file": "pipeline.py"}

def encoding_02(work_dir):
    """BOM in CSV causes header mismatch."""
    Path(f"{work_dir}/data/bom.csv").write_bytes(b"\xef\xbb\xbfname,value\nA,1\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/bom.csv")\nprint(df["name"].tolist())\n')
    return {"fault": "Encoding Error", "error": "KeyError", "file": "pipeline.py"}

def encoding_03(work_dir):
    """Windows-1252 special chars."""
    Path(f"{work_dir}/data/notes.txt").write_bytes(b"Smart quotes: \x93hello\x94\n")
    _write(f"{work_dir}/pipeline.py", 'with open("data/notes.txt", encoding="utf-8") as f:\n    print(f.read())\n')
    return {"fault": "Encoding Error", "error": "UnicodeDecodeError", "file": "pipeline.py"}

def encoding_04(work_dir):
    """Mixed encoding in concatenated files."""
    Path(f"{work_dir}/data/part1.csv").write_bytes(b"name\nAlice\n")
    Path(f"{work_dir}/data/part2.csv").write_bytes(b"name\nJos\xe9\n")
    _write(f"{work_dir}/pipeline.py", 'files = ["data/part1.csv", "data/part2.csv"]\nfor f in files:\n    with open(f, encoding="utf-8") as fh:\n        print(fh.read())\n')
    return {"fault": "Encoding Error", "error": "UnicodeDecodeError", "file": "pipeline.py"}

def encoding_05(work_dir):
    """Null bytes in file."""
    Path(f"{work_dir}/data/broken.csv").write_bytes(b"a,b\n1,2\n\x003,4\n")
    _write(f"{work_dir}/pipeline.py", 'import csv\nwith open("data/broken.csv") as f:\n    reader = csv.reader(f)\n    for row in reader:\n        assert "\\x00" not in str(row), "Null byte found"\n')
    return {"fault": "Encoding Error", "error": "AssertionError", "file": "pipeline.py"}


# ============================================================
# Category 4: Connection/Timeout (5 faults)
# ============================================================

def connection_01(work_dir):
    """HTTP request to unreachable host."""
    _write(f"{work_dir}/pipeline.py", 'import urllib.request\ndata = urllib.request.urlopen("http://192.0.2.1:9999/api", timeout=2).read()\nprint(data)\n')
    return {"fault": "Connection/Timeout", "error": "URLError", "file": "pipeline.py"}

def connection_02(work_dir):
    """Connect to wrong port."""
    _write(f"{work_dir}/pipeline.py", 'import socket\ns = socket.create_connection(("localhost", 59999), timeout=2)\nprint(s.recv(100))\n')
    return {"fault": "Connection/Timeout", "error": "ConnectionRefusedError", "file": "pipeline.py"}

def connection_03(work_dir):
    """SQLite database file missing."""
    _write(f"{work_dir}/pipeline.py", 'import sqlite3\nconn = sqlite3.connect("data/missing.db")\ncursor = conn.execute("SELECT * FROM users")\nprint(cursor.fetchall())\n')
    return {"fault": "Connection/Timeout", "error": "OperationalError", "file": "pipeline.py"}

def connection_04(work_dir):
    """DNS resolution failure."""
    _write(f"{work_dir}/pipeline.py", 'import urllib.request\ndata = urllib.request.urlopen("http://this.host.does.not.exist.invalid/api", timeout=3).read()\nprint(data)\n')
    return {"fault": "Connection/Timeout", "error": "URLError", "file": "pipeline.py"}

def connection_05(work_dir):
    """Socket timeout."""
    _write(f"{work_dir}/pipeline.py", 'import socket\ns = socket.socket()\ns.settimeout(1)\ns.connect(("192.0.2.1", 80))\nprint(s.recv(100))\n')
    return {"fault": "Connection/Timeout", "error": "TimeoutError", "file": "pipeline.py"}


# ============================================================
# Category 5: Type Mismatch (5 faults)
# ============================================================

def type_mismatch_01(work_dir):
    """String in numeric column."""
    _write(f"{work_dir}/data/values.csv", "id,amount\n1,100\n2,N/A\n3,300\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/values.csv")\ndf["amount"] = df["amount"].astype(int)\nprint(df["amount"].sum())\n')
    return {"fault": "Type Mismatch", "error": "ValueError", "file": "pipeline.py"}

def type_mismatch_02(work_dir):
    """Int vs string comparison."""
    _write(f"{work_dir}/pipeline.py", 'data = [{"age": "25"}, {"age": "30"}]\nresult = [d for d in data if d["age"] > 20]\nprint(result)\n')
    return {"fault": "Type Mismatch", "error": "TypeError", "file": "pipeline.py"}

def type_mismatch_03(work_dir):
    """List where dict expected."""
    _write(f"{work_dir}/data/input.json", '[1, 2, 3]')
    _write(f"{work_dir}/pipeline.py", 'import json\ndata = json.load(open("data/input.json"))\nprint(data["values"])\n')
    return {"fault": "Type Mismatch", "error": "TypeError", "file": "pipeline.py"}

def type_mismatch_04(work_dir):
    """Float precision in string formatting."""
    _write(f"{work_dir}/pipeline.py", 'values = [0.1 + 0.2, 0.3]\nassert values[0] == values[1], f"{values[0]} != {values[1]}"\n')
    return {"fault": "Type Mismatch", "error": "AssertionError", "file": "pipeline.py"}

def type_mismatch_05(work_dir):
    """Datetime string not parseable."""
    _write(f"{work_dir}/data/dates.csv", "event,date\nA,2024-01-01\nB,01/15/2024\nC,2024-02-01\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/dates.csv")\ndf["date"] = pd.to_datetime(df["date"], format="%Y-%m-%d")\nprint(df)\n')
    return {"fault": "Type Mismatch", "error": "ValueError", "file": "pipeline.py"}


# ============================================================
# Category 6: File/Path Error (5 faults)
# ============================================================

def file_path_01(work_dir):
    """File does not exist."""
    _write(f"{work_dir}/pipeline.py", 'with open("data/missing_file.csv") as f:\n    print(f.read())\n')
    return {"fault": "File/Path Error", "error": "FileNotFoundError", "file": "pipeline.py"}

def file_path_02(work_dir):
    """Wrong relative path."""
    _write(f"{work_dir}/data/real.csv", "a\n1\n")
    _write(f"{work_dir}/pipeline.py", 'with open("real.csv") as f:\n    print(f.read())\n')
    return {"fault": "File/Path Error", "error": "FileNotFoundError", "file": "pipeline.py"}

def file_path_03(work_dir):
    """Directory instead of file."""
    os.makedirs(f"{work_dir}/data/output", exist_ok=True)
    _write(f"{work_dir}/pipeline.py", 'with open("data/output") as f:\n    print(f.read())\n')
    return {"fault": "File/Path Error", "error": "IsADirectoryError", "file": "pipeline.py"}

def file_path_04(work_dir):
    """Typo in filename."""
    _write(f"{work_dir}/data/report_2024.csv", "a\n1\n")
    _write(f"{work_dir}/pipeline.py", 'with open("data/report_2023.csv") as f:\n    print(f.read())\n')
    return {"fault": "File/Path Error", "error": "FileNotFoundError", "file": "pipeline.py"}

def file_path_05(work_dir):
    """Output directory doesn't exist."""
    _write(f"{work_dir}/pipeline.py", 'with open("output/results/report.txt", "w") as f:\n    f.write("done")\n')
    return {"fault": "File/Path Error", "error": "FileNotFoundError", "file": "pipeline.py"}


# ============================================================
# Category 7: Resource Exhaustion (5 faults)
# ============================================================

def resource_01(work_dir):
    """Infinite list growth (simulated with assertion)."""
    _write(f"{work_dir}/pipeline.py", 'data = list(range(10**7))\nassert len(data) < 1000, f"Too many items: {len(data)}"\n')
    return {"fault": "Resource Exhaustion", "error": "AssertionError", "file": "pipeline.py"}

def resource_02(work_dir):
    """Recursive function without base case limit."""
    _write(f"{work_dir}/pipeline.py", 'def process(n):\n    return process(n + 1)\nprocess(0)\n')
    return {"fault": "Resource Exhaustion", "error": "RecursionError", "file": "pipeline.py"}

def resource_03(work_dir):
    """String concatenation in loop (quadratic)."""
    _write(f"{work_dir}/pipeline.py", 'result = ""\nfor i in range(100000):\n    result += f"line {i}\\n"\nassert len(result) < 1000, "Output too large"\n')
    return {"fault": "Resource Exhaustion", "error": "AssertionError", "file": "pipeline.py"}

def resource_04(work_dir):
    """Cartesian product explosion."""
    _write(f"{work_dir}/pipeline.py", 'a = list(range(1000))\nb = list(range(1000))\ncross = [(x, y) for x in a for y in b]\nassert len(cross) < 10000, f"Cartesian product too large: {len(cross)}"\n')
    return {"fault": "Resource Exhaustion", "error": "AssertionError", "file": "pipeline.py"}

def resource_05(work_dir):
    """Max recursion depth."""
    _write(f"{work_dir}/pipeline.py", 'import sys\nsys.setrecursionlimit(50)\ndef fib(n):\n    if n <= 1: return n\n    return fib(n-1) + fib(n-2)\nprint(fib(100))\n')
    return {"fault": "Resource Exhaustion", "error": "RecursionError", "file": "pipeline.py"}


# ============================================================
# Category 8: Dependency Issue (5 faults)
# ============================================================

def dependency_01(work_dir):
    """Import non-existent module."""
    _write(f"{work_dir}/pipeline.py", 'import nonexistent_module\nprint(nonexistent_module.run())\n')
    return {"fault": "Dependency Issue", "error": "ModuleNotFoundError", "file": "pipeline.py"}

def dependency_02(work_dir):
    """Import from wrong submodule."""
    _write(f"{work_dir}/pipeline.py", 'from collections import DataFrame\nprint(DataFrame())\n')
    return {"fault": "Dependency Issue", "error": "ImportError", "file": "pipeline.py"}

def dependency_03(work_dir):
    """Missing optional dependency."""
    _write(f"{work_dir}/pipeline.py", 'import xlrd\nprint(xlrd.__version__)\n')
    return {"fault": "Dependency Issue", "error": "ModuleNotFoundError", "file": "pipeline.py"}

def dependency_04(work_dir):
    """Wrong attribute on module."""
    _write(f"{work_dir}/pipeline.py", 'import os\nprint(os.read_file("test.txt"))\n')
    return {"fault": "Dependency Issue", "error": "AttributeError", "file": "pipeline.py"}

def dependency_05(work_dir):
    """Circular-like import simulation."""
    _write(f"{work_dir}/helper.py", 'from pipeline import main\ndef assist(): return main()\n')
    _write(f"{work_dir}/pipeline.py", 'from helper import assist\ndef main(): return assist()\nmain()\n')
    return {"fault": "Dependency Issue", "error": "ImportError", "file": "pipeline.py"}


# ============================================================
# Category 9: Configuration Error (5 faults)
# ============================================================

def config_error_01(work_dir):
    """Missing required config key."""
    _write(f"{work_dir}/data/config.yaml", "database:\n  host: localhost\n")
    _write(f"{work_dir}/pipeline.py", 'import yaml\nconfig = yaml.safe_load(open("data/config.yaml"))\nprint(config["database"]["port"])\n')
    return {"fault": "Configuration Error", "error": "KeyError", "file": "pipeline.py"}

def config_error_02(work_dir):
    """Malformed YAML."""
    _write(f"{work_dir}/data/config.yaml", "database:\n  host: localhost\n  port: [invalid\n")
    _write(f"{work_dir}/pipeline.py", 'import yaml\nconfig = yaml.safe_load(open("data/config.yaml"))\nprint(config)\n')
    return {"fault": "Configuration Error", "error": "YAMLError", "file": "pipeline.py"}

def config_error_03(work_dir):
    """Missing environment variable."""
    _write(f"{work_dir}/pipeline.py", 'import os\napi_key = os.environ["HEALIX_TEST_API_KEY"]\nprint(f"Key: {api_key}")\n')
    return {"fault": "Configuration Error", "error": "KeyError", "file": "pipeline.py"}

def config_error_04(work_dir):
    """Wrong type in config (string port)."""
    _write(f"{work_dir}/data/config.yaml", 'database:\n  host: localhost\n  port: "not_a_number"\n')
    _write(f"{work_dir}/pipeline.py", 'import yaml\nconfig = yaml.safe_load(open("data/config.yaml"))\nport = int(config["database"]["port"])\nprint(port)\n')
    return {"fault": "Configuration Error", "error": "ValueError", "file": "pipeline.py"}

def config_error_05(work_dir):
    """Malformed JSON config."""
    _write(f"{work_dir}/data/settings.json", '{"key": "value",}')
    _write(f"{work_dir}/pipeline.py", 'import json\nconfig = json.load(open("data/settings.json"))\nprint(config)\n')
    return {"fault": "Configuration Error", "error": "JSONDecodeError", "file": "pipeline.py"}


# ============================================================
# Category 10: Logic/Assertion Error (5 faults)
# ============================================================

def logic_error_01(work_dir):
    """Off-by-one in range."""
    _write(f"{work_dir}/pipeline.py", 'data = [1, 2, 3, 4, 5]\nresult = [data[i] for i in range(len(data) + 1)]\nprint(result)\n')
    return {"fault": "Logic/Assertion Error", "error": "IndexError", "file": "pipeline.py"}

def logic_error_02(work_dir):
    """Division by zero."""
    _write(f"{work_dir}/pipeline.py", 'counts = {"a": 10, "b": 0, "c": 5}\nratios = {k: 100 / v for k, v in counts.items()}\nprint(ratios)\n')
    return {"fault": "Logic/Assertion Error", "error": "ZeroDivisionError", "file": "pipeline.py"}

def logic_error_03(work_dir):
    """Wrong dict unpacking."""
    _write(f"{work_dir}/pipeline.py", 'def process(a, b, c):\n    return a + b + c\ndata = {"a": 1, "b": 2}\nprint(process(**data))\n')
    return {"fault": "Logic/Assertion Error", "error": "TypeError", "file": "pipeline.py"}

def logic_error_04(work_dir):
    """Assert on wrong shape."""
    _write(f"{work_dir}/data/matrix.csv", "a,b\n1,2\n3,4\n5,6\n")
    _write(f"{work_dir}/pipeline.py", 'import pandas as pd\ndf = pd.read_csv("data/matrix.csv")\nassert df.shape == (2, 2), f"Expected (2,2) got {df.shape}"\n')
    return {"fault": "Logic/Assertion Error", "error": "AssertionError", "file": "pipeline.py"}

def logic_error_05(work_dir):
    """Infinite loop guard."""
    _write(f"{work_dir}/pipeline.py", 'i = 0\nwhile i < 10:\n    if i == 5:\n        continue\n    print(i)\n    i += 1\n')
    return {"fault": "Logic/Assertion Error", "error": "timeout/hang", "file": "pipeline.py"}


# ============================================================
# Registry of all 50 faults
# ============================================================

ALL_FAULTS = [
    schema_drift_01, schema_drift_02, schema_drift_03, schema_drift_04, schema_drift_05,
    null_data_01, null_data_02, null_data_03, null_data_04, null_data_05,
    encoding_01, encoding_02, encoding_03, encoding_04, encoding_05,
    connection_01, connection_02, connection_03, connection_04, connection_05,
    type_mismatch_01, type_mismatch_02, type_mismatch_03, type_mismatch_04, type_mismatch_05,
    file_path_01, file_path_02, file_path_03, file_path_04, file_path_05,
    resource_01, resource_02, resource_03, resource_04, resource_05,
    dependency_01, dependency_02, dependency_03, dependency_04, dependency_05,
    config_error_01, config_error_02, config_error_03, config_error_04, config_error_05,
    logic_error_01, logic_error_02, logic_error_03, logic_error_04, logic_error_05,
]
