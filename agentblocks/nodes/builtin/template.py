from typing import Any, Dict
from agentblocks.engine.node import Node
from jinja2 import Template


class TemplateNode(Node):
    """Render Jinja2 templates"""
    node_type = "template"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        template_str = self.config.get("template", "")
        t = Template(template_str)
        result = t.render(**inputs)
        return {"result": result}

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "template", "description": "Render Jinja2 templates with input variables",
            "config": {"template": {"type": "string"}},
            "inputs": [{"name": "data", "type": "any"}], "outputs": [{"name": "result", "type": "string"}],
        }
