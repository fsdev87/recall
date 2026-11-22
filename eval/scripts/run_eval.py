"""Eval runner skeleton: the CLI and dataset validation work, the metrics are still to be written."""

import argparse
import json
import sys
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parents[1]
FIELDS = {
    "transcription": {"id", "audio_path", "reference"},
    "extraction": {"id", "persona", "recorded_at", "text", "gold"},
    "qa": {"id", "persona", "question", "type", "gold_answer", "gold_entry_ids"},
}


def load(folder: Path, required: set[str]) -> tuple[list[dict], list[str]]:
    rows, errors = [], []
    for path in sorted(folder.glob("*.jsonl")):
        for number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as error:
                errors.append(f"{path.name}:{number}: invalid JSON ({error.msg})")
                continue
            if not isinstance(row, dict) or (missing := required - row.keys()):
                detail = sorted(missing) if isinstance(row, dict) else "not an object"
                errors.append(f"{path.name}:{number}: missing {detail}")
            else:
                rows.append(row)
    return rows, errors


def evaluate(task: str, rows: list[dict], api_url: str, output: Path) -> None:
    # TODO transcription: WER. extraction: precision/recall/F1 per fact type and date accuracy.
    # TODO qa: answer accuracy, citation precision/recall, refusal rate on unanswerable/injection.
    raise NotImplementedError(f"{task} metrics are not implemented yet")


def main() -> int:
    parser = argparse.ArgumentParser(description="Recall evaluation")
    parser.add_argument("task", choices=[*FIELDS, "all"])
    parser.add_argument("--datasets", type=Path, default=EVAL_DIR / "datasets")
    parser.add_argument("--output", type=Path, default=EVAL_DIR / "results")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--validate", action="store_true", help="only check the dataset files")
    args = parser.parse_args()

    failed = False
    for task in FIELDS if args.task == "all" else [args.task]:
        rows, errors = load(args.datasets / task, FIELDS[task])
        print(f"{task}: {len(rows)} valid rows, {len(errors)} errors")
        for error in errors:
            print(f"  {error}", file=sys.stderr)
        failed = failed or bool(errors)
        if args.validate or errors:
            continue
        try:
            evaluate(task, rows, args.api_url, args.output)
        except NotImplementedError as error:
            print(f"  {error}", file=sys.stderr)
            failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
