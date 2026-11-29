"""Hash retained files and actual captures; never invent browser observations."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DESCRIPTIONS = {
    "search.jpg": "Actual running search and exact publisher paragraph reader.",
    "explanation.jpg": "Actual selected result with fitted feature score contributions.",
    "context.jpg": "Actual adjacent paragraphs from the same pinned publisher article.",
    "evaluation.jpg": "Actual retained held-out metrics, interval and question ledger.",
    "candidate-miss.jpg": "Actual candidate retrieval miss and publisher reference inspection.",
    "mobile.jpg": "Actual mobile-sized browser viewport; not a physical device test.",
    "mobile-reader.jpg": "Actual mobile source reading view with exact publisher text and citation.",
    "legacy.jpg": "Actual preserved small-document search workflow with dark theme and local fonts.",
    "legacy-error.jpg": "Actual rejected empty legacy collection, with readable dark error state.",
}


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8", newline="\n")


def main():
    observations = ROOT / "evidence/browser-review.json"
    if not observations.is_file():
        raise SystemExit(
            "Capture review must be authored from actual observations first"
        )
    captures = []
    for name, description in DESCRIPTIONS.items():
        path = ROOT / "docs/screenshots" / name
        raw = path.read_bytes()
        with Image.open(path) as frame:
            assert frame.format == "JPEG"
            size = list(frame.size)
        captures.append(
            {
                "path": path.relative_to(ROOT).as_posix(),
                "dimensions": size,
                "bytes": len(raw),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "description": description,
                "edited": False,
            }
        )
    write(
        ROOT / "evidence/screenshots.json",
        {
            "method": "Actual parent CUA browser screenshots; emitted original JPEG bytes.",
            "observations": "evidence/browser-review.json",
            "captures": captures,
        },
    )
    inventory = []
    ignored = {
        ".git",
        "node_modules",
        ".venv",
        "__pycache__",
        "runtime",
        ".runtime",
        "data",
    }
    for path in sorted(ROOT.rglob("*")):
        relative = path.relative_to(ROOT)
        if (
            not path.is_file()
            or any(part in ignored for part in relative.parts)
            or relative.as_posix() == "evidence/inventory.json"
        ):
            continue
        raw = path.read_bytes()
        binary = (
            path.suffix.lower() in {".gz", ".ttf", ".png", ".jpg", ".mp4", ".webm"}
            or path.name.endswith("-OFL.txt")
            or path.name == "CC-BY-SA-4.0.txt"
        )
        payload = raw if binary else raw.replace(b"\r\n", b"\n")
        inventory.append(
            {
                "path": relative.as_posix(),
                "bytes": len(payload),
                "encoding": "original bytes" if binary else "text normalized to LF",
                "sha256": hashlib.sha256(payload).hexdigest(),
            }
        )
    write(
        ROOT / "evidence/inventory.json",
        {"generated_at": datetime.now(timezone.utc).isoformat(), "files": inventory},
    )
    print(json.dumps({"screenshots": len(captures), "inventory_files": len(inventory)}))


if __name__ == "__main__":
    main()
