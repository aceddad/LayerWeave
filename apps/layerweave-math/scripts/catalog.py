"""Regenerate the packaged stdio catalog from the installed editable version."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from layerweave_math import Notebook
from layerweave_math.__main__ import server
from layerweave_math.discovery import build_catalog

base = Path(__file__).resolve().parents[1]
(base / "scratch").mkdir(exist_ok=True)
with TemporaryDirectory(dir=base / "scratch") as folder:
    catalog = asyncio.run(build_catalog(server(Notebook(Path(folder) / "catalog.db"))))
    dest = base / "src/layerweave_math/catalog.json"
    dest.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(len(catalog["tools/list"]["tools"]), "tools in", dest)
