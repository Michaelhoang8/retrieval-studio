"""Canonical, bounded corpus and artifact serialization."""

import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "train-v1.1.json": "3527663986b8295af4f7fcdff1ba1ff3f72d07d61a20f487cb238a6ef92fd955",
    "dev-v1.1.json": "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9",
}


def strict_json(payload):
    def reject_constant(value):
        raise ValueError("Nonfinite JSON constant: " + value)

    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key: " + key)
            result[key] = value
        return result

    return json.loads(
        payload, parse_constant=reject_constant, object_pairs_hook=unique_object
    )


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def canonical(value):
    return (
        json.dumps(
            value,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n"
    ).encode("utf-8")


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )


def source_document(name, root=ROOT):
    with gzip.open(root / "corpus/source" / (name + ".gz"), "rb") as stream:
        raw = stream.read(40_000_001)
    if len(raw) > 40_000_000 or digest(raw) != SOURCES[name]:
        raise ValueError("Publisher source digest mismatch: " + name)
    return strict_json(raw)


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = b"".join(canonical(row) for row in rows)
    path.write_bytes(gzip.compress(raw, compresslevel=9, mtime=0))
    return {
        "file": path.relative_to(ROOT).as_posix(),
        "rows": len(rows),
        "logical_sha256": digest(raw),
        "gzip_sha256": digest(path.read_bytes()),
    }


def load_rows(path, expected=None, maximum=40_000_000):
    with gzip.open(path, "rb") as stream:
        raw = stream.read(maximum + 1)
    if len(raw) > maximum:
        raise ValueError("Corpus exceeds its byte limit")
    if expected and digest(raw) != expected:
        raise ValueError("Corpus logical digest mismatch")
    return [strict_json(line) for line in raw.splitlines()]
