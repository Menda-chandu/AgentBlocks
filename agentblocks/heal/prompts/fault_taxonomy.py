FAULT_TAXONOMY = """## Fault Taxonomy (10 Categories)

1. **Schema Drift** — Column/field names changed or missing. Regex: KeyError, column not found.
2. **Null/Missing Data** — Unexpected NaN/None values causing failures. Regex: NaN, empty DataFrame, None.
3. **Encoding Error** — Character encoding mismatch (UTF-8 vs Latin-1). Regex: UnicodeDecodeError, codec.
4. **Connection/Timeout** — API, database, or network failures. Regex: ConnectionError, 504, 429.
5. **Type Mismatch** — Wrong data type (string in numeric field). Regex: TypeError, ValueError on cast.
6. **File/Path Error** — File not found, moved, or permission denied. Regex: FileNotFoundError, PermissionError.
7. **Resource Exhaustion** — Out of memory, disk full, too much data. Regex: MemoryError, OOM, Killed.
8. **Dependency Issue** — Missing module, wrong version, import error. Regex: ModuleNotFoundError, ImportError.
9. **Configuration Error** — Bad config values, missing env vars, malformed YAML. Regex: KeyError in config, YAMLError.
10. **Logic/Assertion Error** — Code logic bug, wrong output shape, failed assertion. Regex: AssertionError, wrong shape.
"""

FAULT_CATEGORIES = [
    "Schema Drift",
    "Null/Missing Data",
    "Encoding Error",
    "Connection/Timeout",
    "Type Mismatch",
    "File/Path Error",
    "Resource Exhaustion",
    "Dependency Issue",
    "Configuration Error",
    "Logic/Assertion Error",
]
