"""Validate sources and create the allowlisted manual-install package locally."""

import ast
import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / "follow_up"


def build():
    files = sorted(
        path
        for path in COMPONENT.rglob("*")
        if path.suffix in {".py", ".js", ".json"} and "__pycache__" not in path.parts
    )
    for path in files:
        text = path.read_text(encoding="utf-8")
        if path.suffix == ".py":
            ast.parse(text, filename=str(path))
        if path.suffix == ".json":
            json.loads(text)
    manifest = json.loads((COMPONENT / "manifest.json").read_text())
    assert manifest["domain"] == "follow_up" and manifest["config_flow"]
    assert json.loads((ROOT / "hacs.json").read_text())["name"] == "Follow Up"
    for filename in ("README.md", "INSTALL_DA.md", "TESTING.md", "PRODUCT-TEXT.md", "LICENSE"):
        files.append(ROOT / filename)
    package = ROOT / "Follow-Up-test.zip"
    with zipfile.ZipFile(package, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(package) as archive:
        assert archive.testzip() is None
        assert "custom_components/follow_up/__init__.py" in archive.namelist()
        assert not any(
            ".storage" in name
            or ".env" in name
            or "__pycache__" in name
            or name.startswith(".git/")
            for name in archive.namelist()
        )
    digest = hashlib.sha256(package.read_bytes()).hexdigest()
    (ROOT / "Follow-Up-test.sha256").write_text(f"{digest}  {package.name}\n", encoding="utf-8")
    print(f"Validated {len(files)} packaged files; version {manifest['version']}; SHA-256 {digest}")


if __name__ == "__main__":
    build()
