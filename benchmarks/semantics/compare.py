"""Compare paired live benchmark runs using the provisional URI review."""

import argparse
import json
from pathlib import Path

from summarize import summarize

parser = argparse.ArgumentParser()
parser.add_argument("results", type=Path)
args = parser.parse_args()
root = Path(__file__).parent
cases = json.loads((root / "reference.json").read_text())["cases"]
judgments = json.loads((root / "judgments.json").read_text())["cases"]
comparison = {}
for case, reference in cases.items():
    comparison[case] = {}
    for mode in ("baseline", "optimized2"):
        directory = args.results / (mode + "-" + case) / "run"
        report, instrumentation = (
            directory / "report.json",
            directory / "instrumentation.json",
        )
        if report.is_file() and instrumentation.is_file():
            comparison[case][mode] = summarize(
                json.loads(report.read_text()),
                json.loads(instrumentation.read_text()),
                reference,
                judgments.get(case, {}),
            )
print(json.dumps(comparison, indent=2))
