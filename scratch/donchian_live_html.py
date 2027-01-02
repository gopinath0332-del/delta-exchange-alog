"""Writes the data of donchian_live_report.py into one self-contained HTML file (no network, no libraries)."""

import json
from pathlib import Path

TEMPLATE = Path(__file__).with_name("donchian_live_report.tmpl")


def write(data, path="reports/donchian_live/report.html"):
    text = json.dumps(data, default=float).replace("<", "\\u003c")
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(TEMPLATE.read_text().replace("/*DATA*/null", text))
    print("HTML", path)
