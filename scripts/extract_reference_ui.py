"""Extract the supplied MHTML's reusable UI rules; no page data or identity assets."""
from email import policy
from email.parser import BytesParser
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import re

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "页面结构源" / "融合交易.mhtml"
COMPONENTS = ("el-button", "el-input", "el-radio", "el-tag", "el-dialog", "el-tabs", "el-card")


class Styles(HTMLParser):
    def __init__(self):
        super().__init__()
        self.refs = []
        self.inside = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "link" and attrs.get("rel") == "stylesheet":
            self.refs.append(("link", attrs["href"]))
        if tag == "style":
            self.inside = True
            self.refs.append(("inline", ""))

    def handle_data(self, value):
        if self.inside:
            kind, current = self.refs[-1]
            self.refs[-1] = (kind, current + value)

    def handle_endtag(self, tag):
        if tag == "style":
            self.inside = False


def main():
    raw = SOURCE.read_bytes()
    parts = list(BytesParser(policy=policy.default).parsebytes(raw).walk())
    resources = {}
    document = None
    for part in parts:
        location = part.get("Content-Location", "")
        if part.get_content_type() in {"text/html", "text/css"}:
            value = part.get_payload(decode=True).decode("utf-8", errors="replace")
            resources[location] = value
            if "rollMatchTrade?" in location:
                document = value
    if document is None:
        raise RuntimeError("Fusion trading document is missing")
    parser = Styles()
    parser.feed(document)
    rules = []
    for kind, value in parser.refs:
        text = resources.get(value, "") if kind == "link" else value
        for selector, declaration in re.findall(r"([^{}]+)\{([^{}]*)\}", text):
            selected = [s.strip() for s in selector.split(",")
                        if re.match(r"^\." + r"|^\.".join(COMPONENTS), s.strip())]
            if not selected or "url(" in declaration:
                continue
            rule = ", ".join(selected) + " { " + declaration.strip() + " }"
            # Keep the source order: later base rules are followed by their variants.
            # Deduplication would change CSS precedence across the captured bundles.
            rules.append(rule)
    output = ROOT / "static" / "reference-components.css"
    output.write_text("/* Extracted from supplied fusion MHTML; run scripts/extract_reference_ui.py. */\n"
                      + "\n".join(rules) + "\n", encoding="utf-8")
    manifest = {"source": "页面结构源/融合交易.mhtml", "sha256": sha256(raw).hexdigest(),
                "rules": len(rules), "table_column_widths": [120, 80, 80, 80, 80, 80, 80, 80, 100, 100, 100, 100, 130],
                "trade_dialog_width": 580, "cancel_dialog_width": "70vw"}
    (ROOT / "static" / "reference-ui-manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Extracted {len(rules)} UI rules")


if __name__ == "__main__":
    main()
