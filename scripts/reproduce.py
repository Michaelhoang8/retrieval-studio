"""Rebuild in a disposable checkout; never replace retained research artifacts."""

from datetime import datetime, timezone
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def main():
    checks = []
    with tempfile.TemporaryDirectory(prefix="retrieval-reproduction-") as folder:
        candidate = Path(folder)
        for name in ("study", "scripts", "corpus"):
            shutil.copytree(
                ROOT / name,
                candidate / name,
                ignore=shutil.ignore_patterns("__pycache__"),
            )
        for script in ("prepare_corpus.py", "train_ranker.py"):
            subprocess.run(
                [sys.executable, str(candidate / "scripts" / script)],
                cwd=candidate,
                check=True,
            )
        for name in ("passages", "queries"):
            relative = "corpus/" + name + ".jsonl.gz"
            exact = gzip.decompress(
                (candidate / relative).read_bytes()
            ) == gzip.decompress((ROOT / relative).read_bytes())
            checks.append({"name": name + " exact logical bytes", "passed": exact})
        before, after = load(ROOT / "artifacts/ranker.json"), load(
            candidate / "artifacts/ranker.json"
        )
        checks.append(
            {
                "name": "frozen default and provenance",
                "passed": all(
                    before[key] == after[key]
                    for key in (
                        "default",
                        "source_sha256",
                        "training_source_sha256_lf",
                        "training_pairs",
                        "training_feature_rows",
                        "feature_version",
                    )
                ),
            }
        )
        for name in before["models"]:
            for field in ("mean", "scale", "weights"):
                error = max(
                    abs(a - b)
                    for a, b in zip(
                        before["models"][name][field],
                        after["models"][name][field],
                        strict=True,
                    )
                )
                checks.append(
                    {
                        "name": name + " " + field,
                        "maximum_absolute_delta": error,
                        "bound": 1e-7,
                        "passed": error <= 1e-7,
                    }
                )
            checks.append(
                {
                    "name": name + " selected regularization",
                    "passed": before["models"][name]["regularization"]
                    == after["models"][name]["regularization"],
                }
            )
        old_cases = [
            json.loads(line)
            for line in gzip.decompress(
                (ROOT / "artifacts/heldout.jsonl.gz").read_bytes()
            ).splitlines()
        ]
        new_cases = [
            json.loads(line)
            for line in gzip.decompress(
                (candidate / "artifacts/heldout.jsonl.gz").read_bytes()
            ).splitlines()
        ]
        fields = (
            "id",
            "title",
            "query",
            "expected_id",
            "rankings",
            "metrics",
            "failure_stage",
        )
        changed = [
            a["id"]
            for a, b in zip(old_cases, new_cases)
            if any(a[field] != b[field] for field in fields)
        ]
        checks.append(
            {
                "name": "all held-out identities rankings and metrics",
                "changed_ids": changed,
                "passed": not changed and len(old_cases) == len(new_cases) == 960,
            }
        )
        report = {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "passed": all(c["passed"] for c in checks),
            "method": "Disposable full source/corpus rebuild. Exact logical corpus, selected lambda, default, identities and rankings; numeric model components bounded at 1e-7. Timings excluded.",
            "checks": checks,
            "candidate_evaluation": load(candidate / "artifacts/evaluation.json"),
            "baseline_model_sha256": hashlib.sha256(
                (ROOT / "artifacts/ranker.json").read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest(),
        }
        (ROOT / "runtime").mkdir(exist_ok=True)
        (ROOT / "runtime/reproduction.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        print(json.dumps({"passed": report["passed"], "checks": checks}, indent=2))
        if not report["passed"]:
            raise SystemExit(
                "Reproduction differs; inspect runtime/reproduction.json before changing any bound"
            )


if __name__ == "__main__":
    main()
