"""
Run one coin scan by hand and print the alerts instead of sending them.

Human only: get_config() loads config/.env and connects to Firestore. State goes to a temp folder.
Run from the repo root:  venv/bin/python scratch/test_coin_scanner.py
"""

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

import core.coin_scanner as cs
from api.rest_client import DeltaRestClient
from core.config import get_config
from core.runner import _scanner_messages


def main():
    config = get_config()
    with tempfile.TemporaryDirectory() as folder:
        cs.STATE_FILE = f"{folder}/state.json"
        cs.OI_SNAPSHOTS_FILE = f"{folder}/oi.json"
        result = cs.NewCoinScanner(DeltaRestClient(config), config).run_daily_scan()
    for title, text, _ in _scanner_messages(result):
        print(f"\n=== {title} ===\n{text}")


if __name__ == "__main__":
    main()
