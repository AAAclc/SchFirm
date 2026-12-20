"""Build a portable SchFirm core archive from reviewed inputs and the project wheel."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
INPUTS = "evals/contest/fixtures/inputs.json"
# Local experiments in src/ must never silently enter a release.
MODULES = (
    "__init__", "cli", "compact", "envelope", "native_sch", "netlist",
    "resource_check", "skills_bridge", "timing", "v3_log",
)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build(output: Path) -> Path:
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = metadata["project"]["version"]
    files = {
        name: (ROOT / name).read_bytes()
        for name in ("LICENSE", "THIRD_PARTY_NOTICES.md", "manifest.json", INPUTS)
    }
    manifest = json.loads(files["manifest.json"])
    if version != manifest["version"]:
        raise ValueError("pyproject.toml and manifest.json disagree on version")
    files["INSTALL.md"] = (ROOT / "evals/contest/INSTALL-core.md").read_bytes()
    inputs = json.loads(files[INPUTS])
    reviewed = inputs["sha256"] | inputs["review_sha256"]
    for name, expected in reviewed.items():
        source = (ROOT / name).resolve()
        if not source.is_relative_to(ROOT) or source.relative_to(ROOT).as_posix() != name:
            raise ValueError(name)
        data = source.read_bytes()
        if digest(data) != expected:
            raise ValueError(f"Unexpected contents: {name}")
        files[name] = data

    # Isolate the build backend from local archives, caches and editable installs.
    with tempfile.TemporaryDirectory() as temp:
        stage = Path(temp)
        sources = ROOT / "src/schfirm"
        for path in [
            ROOT / "pyproject.toml", ROOT / "README.md", ROOT / "LICENSE", ROOT / "manifest.json",
            *(sources / f"{module}.py" for module in MODULES),
        ]:
            if path.resolve() != path:
                raise ValueError(f"Unexpected source link: {path.name}")
            dest = stage / path.relative_to(ROOT)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
        subprocess.run(
            [os.environ.get("UV") or "uv", "build", "--wheel"], cwd=stage, check=True
        )
        wheel, = (stage / "dist").glob("*.whl")
        files[wheel.name] = wheel.read_bytes()

    files["SHA256SUMS"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / f"schfirm-core-{version}.zip"
    with ZipFile(archive, "w") as bundle:
        for name, data in sorted(files.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data, compress_type=ZIP_DEFLATED)
    archive.with_suffix(".zip.sha256").write_bytes(
        f"{digest(archive.read_bytes())}  {archive.name}\n".encode()
    )
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=ROOT / "dist")
    print(build(parser.parse_args().output))
