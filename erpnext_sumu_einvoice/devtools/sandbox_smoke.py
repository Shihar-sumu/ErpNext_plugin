#!/usr/bin/env python3
"""Smoke test of the SUMU client against a real environment (developer tool, not part of the test suite).

    SUMU_API_KEY=your_sandbox_api_key SUMU_BASE_URL=https://sandbox.api.joinsumu.com/v1/api \
        python3 erpnext_sumu_einvoice/devtools/sandbox_smoke.py

No key is stored in this repository.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from erpnext_sumu_einvoice.sumu import SumuClient  # noqa: E402


def main():
    key = os.environ.get("SUMU_API_KEY")
    if not key:
        print("Set SUMU_API_KEY to run this test.")
        return 0
    client = SumuClient(api_key=key, base_url=os.environ.get("SUMU_BASE_URL"), environment="test")
    print("health:", client.health_check())
    print("taxpayers:", len((client.verify_key() or {}).get("docs") or []))
    print("OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
