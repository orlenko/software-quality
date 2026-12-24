"""Run the tests: invented data, no network, no external services."""
from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys
import unittest

if not sys.flags.isolated or not sys.flags.no_site:
    raise SystemExit("use python3 -I -S tools/test.py")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def selected(items, pattern):
    for item in items:
        if isinstance(item, unittest.TestSuite):
            yield from selected(item, pattern)
        elif pattern.search(item.id()):
            yield item


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--match", help="run only test IDs matching this regular expression")
    args = parser.parse_args()
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    if args.match:
        suite = unittest.TestSuite(selected(suite, re.compile(args.match)))
    if suite.countTestCases() == 0:
        raise SystemExit("no tests found")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
