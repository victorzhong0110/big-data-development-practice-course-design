"""Check local static imports without loading model code or compiled extensions."""
import ast
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "stability/evidence/loader/sources.sha256"
EXTERNAL = {"numpy", "scipy", "sklearn", "lightgbm"}


def closure():
    pending = ["unified"]
    found = set()
    while pending:
        name = pending.pop()
        if name in sys.stdlib_module_names or name in EXTERNAL:
            continue
        paths = [ROOT / base / (name + ".py")
                 for base in ("research", "adaptive", "roles", "stability")]
        matches = [p for p in paths if p.is_file()]
        if len(matches) != 1:
            raise ValueError("unresolved or ambiguous import: " + name)
        path = matches[0]
        if path in found:
            continue
        found.add(path)
        for node in ast.walk(ast.parse(path.read_bytes())):
            if isinstance(node, ast.Import):
                pending.extend(item.name.split(".")[0] for item in node.names)
            if isinstance(node, ast.ImportFrom):
                if node.level:
                    raise ValueError("relative import requires review")
                pending.append(node.module.split(".")[0])
    return found


def verify():
    files = set()
    for line in MANIFEST.read_text().splitlines():
        digest, name = line.split("  ")
        path = ROOT / name
        if path in files or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("duplicate or mismatched source: " + name)
        files.add(path)
    required = closure()
    missing = required - files
    if missing:
        raise ValueError("missing from manifest: " + str(sorted(missing)))
    print(len(required), "local Python modules covered;", len(files), "digests verified")


if __name__ == "__main__":
    verify()
