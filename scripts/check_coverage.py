"""Enforce line coverage separately from branch coverage."""
import json
import subprocess
import sys

totals = json.loads(subprocess.check_output(
    [sys.executable, "-m", "coverage", "json", "-o", "-"]
))["totals"]
for kind, covered, total in [
    ("Lines", "covered_lines", "num_statements"),
    ("Branches", "covered_branches", "num_branches"),
]:
    if not totals.get(total):
        raise SystemExit(f"No {kind.lower()} measured. Check coverage configuration.")
    print(f"{kind}: {totals[covered]}/{totals[total]} ({totals[covered] / totals[total]:.2%})")
if totals["covered_lines"] * 100 < totals["num_statements"] * 95:
    raise SystemExit("Application line coverage below 95%")
