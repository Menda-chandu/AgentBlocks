from typing import Any, Dict
from agentblocks.engine.node import Node


class WebScraperNode(Node):
    """Scrape web pages — extract text, links, or elements"""
    node_type = "web_scraper"

    async def execute(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        import httpx
        from html.parser import HTMLParser

        url = self.config.get("url", inputs.get("url", ""))
        extract = self.config.get("extract", "text")
        selector = self.config.get("selector", "")

        async with httpx.AsyncClient(follow_redirects=True) as client:
            resp = await client.get(url, headers={"User-Agent": "AgentBlocks/0.1"})
            html = resp.text

        if extract == "raw":
            return {"content": html, "status_code": resp.status_code, "url": str(resp.url)}

        if extract == "links":
            links = []
            class LinkParser(HTMLParser):
                def handle_starttag(self, tag, attrs):
                    if tag == "a":
                        for k, v in attrs:
                            if k == "href" and v:
                                links.append(v)
            LinkParser().feed(html)
            return {"links": links, "count": len(links)}

        # extract == "text" (default)
        class TextParser(HTMLParser):
            def __init__(self):
                super().__init__()
                self.text = []
                self._skip = False
            def handle_starttag(self, tag, attrs):
                if tag in ("script", "style", "noscript"):
                    self._skip = True
            def handle_endtag(self, tag):
                if tag in ("script", "style", "noscript"):
                    self._skip = False
            def handle_data(self, data):
                if not self._skip:
                    stripped = data.strip()
                    if stripped:
                        self.text.append(stripped)

        parser = TextParser()
        parser.feed(html)
        text = "\n".join(parser.text)
        return {"text": text, "length": len(text), "url": str(resp.url)}

    @classmethod
    def get_schema(cls) -> Dict[str, Any]:
        return {
            "type": "web_scraper", "description": "Scrape web pages — extract text, links, or raw HTML",
            "config": {"url": {"type": "string"}, "extract": {"type": "string", "enum": ["text", "links", "raw"]}},
            "inputs": [], "outputs": [{"name": "text", "type": "string"}],
        }
