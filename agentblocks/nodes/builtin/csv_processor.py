from typing import Any, Dict
from agentblocks.engine.node import Node
import csv
import io
import json


class CSVProcessorNode(Node):
    """Parse and generate CSV data"""
    node_type = "csv_processor"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        operation = self.config.get("operation", "parse")

        if operation == "parse":
            text = str(inputs.get("content", inputs.get("data", "")))
            delimiter = self.config.get("delimiter", ",")
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            rows = list(reader)
            return {"rows": rows, "count": len(rows), "columns": list(rows[0].keys()) if rows else []}

        elif operation == "to_csv":
            rows = inputs.get("rows", inputs.get("data", []))
            if not rows:
                return {"csv": "", "count": 0}
            output = io.StringIO()
            writer = csv.DictWriter(output, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
            return {"csv": output.getvalue(), "count": len(rows)}

        elif operation == "filter":
            rows = inputs.get("rows", [])
            field = self.config.get("field", "")
            value = self.config.get("value", "")
            filtered = [r for r in rows if str(r.get(field, "")) == str(value)]
            return {"rows": filtered, "count": len(filtered)}

        else:
            raise ValueError(f"Unknown csv operation: {operation}")

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "csv_processor", "description": "Parse CSV to JSON, JSON to CSV, filter rows",
            "config": {"operation": {"type": "string", "enum": ["parse", "to_csv", "filter"]}, "delimiter": {"type": "string", "optional": True}, "field": {"type": "string", "optional": True}, "value": {"type": "string", "optional": True}},
            "inputs": [{"name": "data", "type": "any"}], "outputs": [{"name": "rows", "type": "array"}],
        }
