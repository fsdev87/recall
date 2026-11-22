"""Functional test pass rate (SPEC 11), from backend/tests/test_functional.py.

    python eval/scripts/functional_pass_rate.py
"""

import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ElementTree
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evallib import common, report

GROUPS = {
    "rules R1-R9": ("test_r",),
    "capture": ("test_text", "test_empty", "test_voice", "test_unsupported", "test_screenshot"),
    "entries, review, facts": ("test_entries", "test_an_unknown", "test_editing", "test_review", "test_commit_"),
    "ask, corrections": ("test_ask", "test_a_correction"),
    "people": ("test_people", "test_person", "test_merge", "test_split"),
    "commitments, dashboard, inbox": ("test_commitments", "test_dashboard", "test_inbox"),
    "conflicts, suggestions": ("test_conflict", "test_suggestion"),
    "anchors, privacy, health": ("test_anchor", "test_export", "test_delete", "test_health"),
}


def group_of(name: str) -> str:
    if name[6:7] == "r" and name[7:8].isdigit():
        return "rules R1-R9"
    for group, prefixes in GROUPS.items():
        if group != "rules R1-R9" and name.startswith(prefixes):
            return group
    return "other"


def main() -> int:
    common.setup()
    backend = common.ROOT / "backend"
    with tempfile.TemporaryDirectory(prefix="recall-tests-", ignore_cleanup_errors=True) as folder:
        out = Path(folder) / "report.xml"
        subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/test_functional.py", f"--junitxml={out}"],
            cwd=backend,
            capture_output=True,
            timeout=600,
        )
        cases = list(ElementTree.parse(out).iter("testcase"))  # our own file, written just above
    outcomes = {
        case.get("name"): case.find("failure") is None and case.find("error") is None and case.find("skipped") is None
        for case in cases
    }
    groups: dict[str, list[bool]] = {}
    for name, passed in outcomes.items():
        groups.setdefault(group_of(name), []).append(passed)
    result = {
        "status": "ok",
        "n": len(outcomes),
        "pass_rate": common.rate(outcomes.values()),
        "by_group": {group: common.rate(values) for group, values in groups.items()},
        "failed": [name for name, passed in outcomes.items() if not passed],
    }
    common.save("functional", result)
    report.write()
    passed = result["pass_rate"]
    print(f"functional tests: {passed['correct']}/{passed['n']} passed")
    return 0 if outcomes and all(outcomes.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
