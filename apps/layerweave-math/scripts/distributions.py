"""Verify Python package contents and stage the matching wheel for npm pack."""

from __future__ import annotations

import argparse
import json
import shutil
import tarfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def build(tag=None):
    spec = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]
    version = spec["version"]
    if tag:
        check(tag == f"math-v{version}", "Tag and project version differ")
    for folder in ("npm", "web"):
        package = json.loads((ROOT / folder / "package.json").read_bytes())
        check(package["version"] == version, f"{folder} and project version differ")
    dist = ROOT / "dist"
    stem = f"layerweave_math-{version}"
    wheel = dist / f"{stem}-py3-none-any.whl"
    source = dist / f"{stem}.tar.gz"
    check(
        set(dist.glob("*.whl")) == {wheel} and set(dist.glob("*.tar.gz")) == {source},
        "Build in a clean dist directory",
    )
    with zipfile.ZipFile(wheel) as z:
        check(z.testzip() is None, "Invalid wheel")
        files = set(z.namelist())
        check(
            all(f.startswith(("layerweave_math/", stem + ".dist-info/")) for f in files),
            "Unexpected package",
        )
        meta = BytesParser().parsebytes(z.read(stem + ".dist-info/METADATA"))
        check(
            meta["Name"] == spec["name"] and meta["Version"] == version, "Incorrect wheel metadata"
        )
        catalog = json.loads(z.read("layerweave_math/catalog.json"))
        check(
            catalog["initialize"]["serverInfo"]["version"] == version,
            "Run scripts/catalog.py to refresh the MCP catalog",
        )
        check(len(catalog["tools/list"]["tools"]) > 0, "Missing MCP tools")
        assets = [p for p in (ROOT / "src/layerweave_math/static").rglob("*") if p.is_file()]
        check(
            len(assets) > 2 and "layerweave_math/static/index.html" in files,
            "Run the web build first",
        )
        for p in assets:
            check(
                z.read(p.relative_to(ROOT / "src").as_posix()) == p.read_bytes(),
                "UI and wheel differ",
            )
    with tarfile.open(source, "r:gz") as tar:
        names = {f.name for f in tar.getmembers()}
        check(f"{stem}/src/layerweave_math/static/index.html" in names, "Missing web app in sdist")
    for name in files | names:
        path = Path(name)
        check(
            not any(
                part
                in {
                    "node_modules",
                    ".venv",
                    "__pycache__",
                    "scratch",
                    "data",
                    "output",
                    ".env",
                    ".npmrc",
                    ".pypirc",
                }
                for part in path.parts
            ),
            f"Private directory in distribution: {name}",
        )
        check(
            path.suffix.lower()
            not in {".sqlite3", ".sqlite", ".db", ".log", ".pem", ".key", ".pyc"},
            f"Unexpected file: {name}",
        )
    stage = ROOT / "npm/wheel"
    stage.mkdir(exist_ok=True)
    shutil.copyfile(wheel, stage / wheel.name)
    print(f"Validated {version}, {len(assets)} web files, staged {wheel.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tag")
    build(parser.parse_args().tag)
