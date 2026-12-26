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


def build(output: Path, *, skill_only: bool = False) -> Path:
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
    # Match .gitattributes for the packaged JSON index only. Reviewed payloads
    # below are always hashed and archived byte-for-byte.
    files[INPUTS] = files[INPUTS].replace(b"\r\n", b"\n")
    inputs = json.loads(files[INPUTS])
    actual_skill_files = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "skills/schfirm").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    )
    if sorted(inputs["core"]) != actual_skill_files:
        raise ValueError("inputs.json core list does not match skills/schfirm/ contents")
    core = manifest.get("core")
    entry = "skills/schfirm/SKILL.md"
    if not isinstance(core, dict) or core.get("skill_entry") != entry:
        raise ValueError("manifest.json core.skill_entry must identify the bundled Skill")
    covered = {entry}
    for field, directory in (
        ("references", "references"),
        ("standalone_scripts", "scripts"),
        ("examples", "examples"),
    ):
        expected_paths = [p for p in actual_skill_files if p.startswith(f"skills/schfirm/{directory}/")]
        declared_paths = core.get(field)
        if not isinstance(declared_paths, list) or not all(isinstance(p, str) for p in declared_paths):
            raise ValueError(f"manifest.json core.{field} must list paths")
        if sorted(declared_paths) != expected_paths:
            raise ValueError(f"manifest.json core.{field} does not match bundled files")
        covered.update(expected_paths)
    if covered != set(actual_skill_files):
        raise ValueError("manifest.json core layout does not cover bundled Skill files")
    if inputs["sha256"].keys() & inputs["review_sha256"].keys():
        raise ValueError("inputs.json has overlapping reviewed inputs")

    missing_core_hashes = sorted(set(actual_skill_files) - set(inputs["sha256"]))
    if missing_core_hashes:
        raise ValueError(f"Unreviewed skill files missing from sha256: {missing_core_hashes}")
    if skill_only:
        reviewed = {name: inputs["sha256"][name] for name in actual_skill_files}
    else:
        reviewed = inputs["sha256"] | inputs["review_sha256"]
    for name, expected in reviewed.items():
        source = (ROOT / name).resolve()
        if not source.is_relative_to(ROOT) or source.relative_to(ROOT).as_posix() != name:
            raise ValueError(name)
        data = source.read_bytes()
        if digest(data) != expected:
            raise ValueError(f"Unexpected contents: {name}")
        files[name] = data

    if skill_only:
        standalone = {name.removeprefix("skills/"): files[name] for name in actual_skill_files}
        standalone["schfirm/LICENSE"] = files["LICENSE"]
        return _archive(output, f"schfirm-skill-{version}.zip", standalone)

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

    return _archive(output, f"schfirm-core-{version}.zip", files)


def _archive(output: Path, filename: str, files: dict[str, bytes]) -> Path:
    files["SHA256SUMS"] = "".join(
        f"{digest(data)}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    output.mkdir(parents=True, exist_ok=True)
    archive = output / filename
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
    parser.add_argument("--skill-only", action="store_true", help="Package just the standalone Skill without uv")
    args = parser.parse_args()
    print(build(args.output, skill_only=args.skill_only))
