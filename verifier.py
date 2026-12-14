#!/usr/bin/env python3
"""Score candidates with the shared task helper."""
import json
from tests.helpers import score_result

if __name__ == "__main__":
    report = score_result()
    print(json.dumps(report, indent=2))
