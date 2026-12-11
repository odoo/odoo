"""Fail CI for skipped suites, missing summaries, failures or too few tests."""

import re
import sys
from pathlib import Path

result = re.findall(
    r"(\d+) failed, (\d+) error\(s\) of (\d+) tests", Path(sys.argv[1]).read_text()
)
assert result, "Odoo did not emit a test result summary"
failed, errors, count = map(int, result[-1])
assert failed == errors == 0 and count >= int(sys.argv[2]), result[-1]
print(f"PASS: {count} executed tests, zero failures or errors")
