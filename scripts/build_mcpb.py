"""Build the Claude Desktop extension: python scripts/build_mcpb.py

An .mcpb file is a ZIP with manifest.json at the root. Only the Python
sources and the license go in, never caches or reports.
"""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "plugins" / "asset-analyst" / "scripts"


def build(out_dir: Path = ROOT / "dist") -> Path:
    manifest = ROOT / "mcpb" / "manifest.json"
    version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"asset-analyst-{version}.mcpb"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.write(manifest, "manifest.json")
        bundle.write(ROOT / "LICENSE", "LICENSE")
        bundle.write(SCRIPTS / "mcp_server.py", "server/mcp_server.py")
        for source in sorted((SCRIPTS / "asset_analyst").rglob("*.py")):
            bundle.write(source, f"server/{source.relative_to(SCRIPTS).as_posix()}")
    return target


if __name__ == "__main__":
    print(build())
