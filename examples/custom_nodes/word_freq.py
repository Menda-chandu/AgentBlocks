"""
word_freq node — count word frequencies in text and return the top N.

Config:
  top_n: how many top words to return (default 5)
  ignore_case: lowercase the text before counting (default true)
  min_length: minimum word length to consider (default 1)

Inputs:
  text: the text to analyze

Outputs:
  top: list of {word, count} sorted by count desc
  total_words: total tokens counted
  unique_words: number of distinct words
"""
import re
from collections import Counter
from typing import Any, Dict

from agentblocks.engine.node import Node


class WordFrequencyNode(Node):
    node_type = "word_freq"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        text = str(inputs.get("text", ""))
        top_n = int(self.config.get("top_n", 5))
        ignore_case = bool(self.config.get("ignore_case", True))
        min_length = int(self.config.get("min_length", 1))

        if ignore_case:
            text = text.lower()

        # Tokenize on word boundaries
        tokens = re.findall(r"\b[a-zA-Z']+\b", text)
        tokens = [t for t in tokens if len(t) >= min_length]

        counter = Counter(tokens)
        top = [{"word": w, "count": c} for w, c in counter.most_common(top_n)]

        return {
            "top": top,
            "total_words": sum(counter.values()),
            "unique_words": len(counter),
        }

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "word_freq",
            "description": "Count word frequencies in text, return top N most common.",
            "config": {
                "top_n": {"type": "integer", "optional": True, "default": 5},
                "ignore_case": {"type": "boolean", "optional": True, "default": True},
                "min_length": {"type": "integer", "optional": True, "default": 1},
            },
            "inputs": [
                {"name": "text", "type": "string"}
            ],
            "outputs": [
                {"name": "top", "type": "array"},
                {"name": "total_words", "type": "integer"},
                {"name": "unique_words", "type": "integer"},
            ],
        }
