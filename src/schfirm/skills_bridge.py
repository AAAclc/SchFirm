"""本机嵌入式 Skill 清单发现、执行前强制核验与严格只读复用桥接层（含 R3/R4/V1 加固）.

遵循设计 §4.2 / §4.3 与补充复核 R3 / R4 / V1：
1. 优先复用用户已安装的嵌入式 Skill（仅调用已确认无写入副作用且通过执行前核验的入口）；
2. **V1 执行前核验**：每次准备执行配套脚本前（无论是 CLI 还是直接调用 `discover_workspace_readonly`，
   也不受 `--category` 显示过滤影响），均强制核对来源、版本、`SKILL.md` 摘要、声明只读范围、
   实际待执行脚本 SHA-256、本地依赖脚本 SHA-256、静态 AST 未声明本地导入以及必需 Python 依赖；
   任一核验不通过即**阻断执行（实际执行次数为 0）**，按 `allow_fallback` 决定回退或明确受阻；
3. 子进程调用强制启用 `-B` 与 `PYTHONDONTWRITEBYTECODE=1`，确保不在目标工程或配套 Skill
   目录生成 `.embeddedskills/` 或 `__pycache__/`；
4. 清单定位优先使用显式参数、可信仓库根或随 wheel 打包的内嵌资源，绝不将用户当前工作目录
   下的任意同名 `manifest.json` 当作受信清单。
"""

from __future__ import annotations

import ast
import hashlib
import importlib.resources as importlib_resources
import importlib.util as importlib_util
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

ENV_SKILL_ROOTS = "SCHFIRM_SKILL_ROOTS"
_SHA_PREFIX_RE = re.compile(r"sha256:([0-9a-fA-F]{8,64})")


def _repo_manifest_path() -> Path | None:
    """仅当确实运行在 SchFirm 源码仓库内时返回仓库根 manifest.json."""
    candidate_root = Path(__file__).resolve().parents[2]
    manifest = candidate_root / "manifest.json"
    if (
        manifest.is_file()
        and (candidate_root / "pyproject.toml").is_file()
        and (candidate_root / "skills" / "schfirm" / "SKILL.md").is_file()
    ):
        return manifest
    return None


def load_manifest(
    manifest_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    """只读加载受信能力清单，返回 `(manifest_dict, manifest_source)`.

    搜索顺序（绝不读取未显式指定的 Path.cwd()/manifest.json）：
    1. 显式传入的 `manifest_path`
    2. 源码仓库根 `manifest.json`（仅在源码仓库结构完整时）
    3. 随包安装的 `schfirm/bundled_manifest.json`
    """
    if manifest_path is not None:
        if not manifest_path.is_file():
            raise FileNotFoundError(f"未找到指定的能力清单文件: {manifest_path}")
        raw_text = manifest_path.read_text(encoding="utf-8")
        source = f"explicit:{manifest_path.resolve().as_posix()}"
    else:
        repo_manifest = _repo_manifest_path()
        if repo_manifest is not None:
            raw_text = repo_manifest.read_text(encoding="utf-8")
            source = "repo_root:manifest.json"
        else:
            bundled = importlib_resources.files("schfirm").joinpath("bundled_manifest.json")
            if not bundled.is_file():
                raise FileNotFoundError(
                    "未找到包内默认清单 schfirm/bundled_manifest.json，请通过 --manifest 显式指定"
                )
            raw_text = bundled.read_text(encoding="utf-8")
            source = "package_bundled:schfirm/bundled_manifest.json"

    data = json.loads(raw_text)
    if not isinstance(data, dict) or "companion_skills" not in data:
        raise ValueError(f"清单格式无效: {source}")
    return data, source


def resolve_skill_search_roots(
    extra_roots: list[Path] | None = None,
) -> tuple[list[Path], str]:
    """解析本机 Skill 发现目录，不扫描无关个人工程目录.

    若设置了环境变量 SCHFIRM_SKILL_ROOTS：
    - 仅搜索其中列出的目录（空串表示纯核心包隔离模式，不回退到用户主目录）。
    否则按：相邻 skills/ 目录 + 宿主标准插件/Skill 目录顺序查找。
    """
    if extra_roots is not None:
        return [p.resolve() for p in extra_roots if p.exists()], "explicit_roots"

    env_val = os.environ.get(ENV_SKILL_ROOTS)
    if env_val is not None:
        stripped = env_val.strip()
        if not stripped:
            return [], "env_isolated_empty"
        roots = [
            Path(part).expanduser().resolve()
            for part in stripped.split(os.pathsep)
            if part.strip()
        ]
        return [r for r in roots if r.exists()], "env_override"

    candidates: list[Path] = []
    repo_skills = Path(__file__).resolve().parents[2] / "skills"
    if repo_skills.is_dir():
        candidates.append(repo_skills)

    home = Path.home()
    plugin_root = home / ".gemini" / "config" / "plugins"
    if plugin_root.is_dir():
        for child in sorted(plugin_root.iterdir()):
            skills_sub = child / "skills"
            if skills_sub.is_dir():
                candidates.append(skills_sub)

    for standard in (
        home / ".codex" / "skills",
        home / ".claude" / "skills",
        home / ".agents" / "skills",
    ):
        if standard.is_dir():
            candidates.append(standard)

    deduped: list[Path] = []
    seen: set[Path] = set()
    for path in candidates:
        resolved = path.resolve()
        if resolved not in seen:
            seen.add(resolved)
            deduped.append(resolved)
    return deduped, "host_default"


def _find_skill_dir(skill_id: str, roots: list[Path]) -> Path | None:
    for root in roots:
        direct = root / skill_id
        if (direct / "SKILL.md").is_file():
            return direct
    return None


def _display_path(path: Path | None, *, redact_home: bool) -> str | None:
    if path is None:
        return None
    if redact_home:
        try:
            rel = path.resolve().relative_to(Path.home().resolve())
            return "~/" + rel.as_posix()
        except ValueError:
            pass
    return path.as_posix()


def _check_file_sha256(file_path: Path, expected_spec: str) -> tuple[str | None, bool | None]:
    if not file_path.is_file():
        return None, False
    actual_sha = hashlib.sha256(file_path.read_bytes()).hexdigest()
    match = _SHA_PREFIX_RE.search(expected_spec or "")
    if not match:
        return actual_sha[:16], None
    expected_prefix = match.group(1).lower()
    return actual_sha[:16], actual_sha.lower().startswith(expected_prefix)


def _check_skill_digest(skill_dir: Path, version_or_digest: str) -> tuple[str, bool | None]:
    actual_prefix, matches = _check_file_sha256(skill_dir / "SKILL.md", version_or_digest)
    return actual_prefix or "", matches


def _collect_local_imported_files(script_path: Path, skill_dir: Path) -> tuple[set[str], list[str]]:
    """静态递归扫描 Python 脚本及其传递导入，完整覆盖本地模块、包内子模块与相对导入（零执行）."""
    discovered: set[str] = set()
    errors: list[str] = []
    visited: set[Path] = set()
    script_resolved = script_path.resolve()
    queue: list[Path] = [script_resolved]
    skill_root = skill_dir.resolve()

    def _record_if_local(cand: Path) -> None:
        if not cand.is_file():
            return
        resolved = cand.resolve()
        try:
            rel_posix = resolved.relative_to(skill_root).as_posix()
        except ValueError:
            return
        if resolved != script_resolved:
            discovered.add(rel_posix)
            if resolved not in visited:
                queue.append(resolved)

    def _resolve_dotted_parts(base_dirs: list[Path], parts: list[str]) -> None:
        if not parts:
            return
        for base_dir in base_dirs:
            for depth in range(1, len(parts) + 1):
                sub = base_dir.joinpath(*parts[:depth])
                _record_if_local(sub.with_suffix(".py"))
                _record_if_local(sub / "__init__.py")

    while queue:
        current = queue.pop(0)
        if current in visited or not current.is_file():
            continue
        visited.add(current)
        try:
            tree = ast.parse(current.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError) as exc:
            rel = current.relative_to(skill_root).as_posix()
            errors.append(f"ast_parse_error:{rel}:{exc}")
            continue

        abs_bases = [current.parent, skill_root]
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    parts = [p for p in alias.name.split(".") if p]
                    _resolve_dotted_parts(abs_bases, parts)
            elif isinstance(node, ast.ImportFrom):
                if node.level > 0:
                    rel_base = current.parent
                    for _ in range(node.level - 1):
                        rel_base = rel_base.parent
                    bases = [rel_base]
                else:
                    bases = abs_bases
                mod_parts = [p for p in (node.module or "").split(".") if p]
                _resolve_dotted_parts(bases, mod_parts)
                for alias in node.names:
                    if alias.name == "*":
                        for base_dir in bases:
                            pkg_dir = base_dir.joinpath(*mod_parts) if mod_parts else base_dir
                            if pkg_dir.is_dir():
                                for py_child in sorted(pkg_dir.glob("*.py")):
                                    _record_if_local(py_child)
                    else:
                        _resolve_dotted_parts(bases, [*mod_parts, alias.name])
            elif isinstance(node, ast.Call):
                fn = node.func
                is_dyn_import = (isinstance(fn, ast.Name) and fn.id == "__import__") or (
                    isinstance(fn, ast.Attribute) and fn.attr == "import_module"
                )
                if is_dyn_import:
                    if (
                        node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)
                    ):
                        parts = [p for p in node.args[0].value.split(".") if p]
                        _resolve_dotted_parts(abs_bases, parts)
                    else:
                        rel = current.relative_to(skill_root).as_posix()
                        fn_label = fn.id if isinstance(fn, ast.Name) else fn.attr
                        errors.append(f"dynamic_import_or_eval_unverifiable:{rel}:{fn_label}")
                elif isinstance(fn, ast.Name) and fn.id in ("exec", "eval"):
                    rel = current.relative_to(skill_root).as_posix()
                    errors.append(f"dynamic_import_or_eval_unverifiable:{rel}:{fn.id}")

    return discovered, sorted(set(errors))


def verify_companion_entrypoint(
    *,
    skill_id: str,
    skill_dir: Path,
    rel_script: str,
    manifest_entry: dict[str, Any] | None,
) -> dict[str, Any]:
    """V1 执行前强制核验：逐项核对来源、版本、SKILL.md、只读范围、目标脚本及本地依赖摘要."""
    reasons: list[str] = []
    dep_results: dict[str, dict[str, Any]] = {}
    norm_script = rel_script.replace("\\", "/")

    if manifest_entry is None:
        return {
            "skill_id": skill_id,
            "script": norm_script,
            "verified": False,
            "reasons": ["missing_manifest_entry"],
            "source": None,
            "version_or_digest": None,
            "read_only_scope": None,
            "skill_md_sha256_prefix": None,
            "skill_md_digest_matches": None,
            "script_sha256_prefix": None,
            "script_digest_matches": None,
            "local_dependencies": dep_results,
        }

    source = str(manifest_entry.get("source") or "").strip()
    version_or_digest = str(manifest_entry.get("version_or_digest") or "").strip()
    if not source:
        reasons.append("missing_manifest_source")
    if not version_or_digest:
        reasons.append("missing_version_or_digest")

    # 1. 核对声明的只读入口与禁写边界
    entrypoints = manifest_entry.get("entrypoints") or {}
    ro_tokens = {
        str(ep).split()[0].replace("\\", "/")
        for ep in entrypoints.get("read_only", [])
        if str(ep).strip()
    }
    mut_tokens = {
        str(ep).split()[0].replace("\\", "/")
        for ep in entrypoints.get("stateful_or_mutating", [])
        if str(ep).strip()
    }
    if norm_script not in ro_tokens:
        reasons.append("entrypoint_not_declared_read_only")
    if norm_script in mut_tokens:
        reasons.append("entrypoint_marked_stateful_or_mutating")

    # 2. 核对 SKILL.md 摘要
    skill_md_prefix, skill_md_match = _check_skill_digest(skill_dir, version_or_digest)
    if skill_md_match is None:
        reasons.append("missing_skill_md_digest_basis")
    elif skill_md_match is False:
        reasons.append("skill_md_digest_mismatch")

    # 3. 核对 read_only_verification 中声明的目标脚本摘要、只读范围与依赖摘要
    ro_ver_map = manifest_entry.get("read_only_verification")
    script_spec = ro_ver_map.get(norm_script) if isinstance(ro_ver_map, dict) else None
    script_path = skill_dir / norm_script
    script_prefix: str | None = None
    script_match: bool | None = None
    read_only_scope: str | None = None

    if not isinstance(script_spec, dict):
        reasons.append("missing_script_verification_metadata")
    else:
        read_only_scope = str(script_spec.get("read_only_scope") or "").strip() or None
        if not read_only_scope:
            reasons.append("missing_read_only_scope")

        expected_script_sha = str(script_spec.get("sha256") or "").strip()
        if not script_path.is_file():
            reasons.append("script_missing")
            script_match = False
        else:
            script_prefix, script_match = _check_file_sha256(script_path, expected_script_sha)
            if script_match is None:
                reasons.append("missing_script_digest_basis")
            elif script_match is False:
                reasons.append("script_digest_mismatch")

        declared_deps = script_spec.get("local_dependencies")
        if not isinstance(declared_deps, dict):
            reasons.append("missing_local_dependencies_declaration")
            declared_deps = {}

        declared_dep_set: set[str] = set()
        for raw_dep, expected_dep_sha in sorted(declared_deps.items()):
            dep_rel = str(raw_dep).replace("\\", "/")
            declared_dep_set.add(dep_rel)
            dep_path = skill_dir / dep_rel
            if not dep_path.is_file():
                dep_results[dep_rel] = {
                    "sha256_prefix": None,
                    "matches": False,
                    "reason": "dependency_missing",
                }
                reasons.append(f"dependency_missing:{dep_rel}")
                continue
            dep_prefix, dep_match = _check_file_sha256(dep_path, str(expected_dep_sha or ""))
            dep_reason: str | None = None
            if dep_match is None:
                dep_reason = f"missing_dependency_digest_basis:{dep_rel}"
                reasons.append(dep_reason)
            elif dep_match is False:
                dep_reason = f"dependency_digest_mismatch:{dep_rel}"
                reasons.append(dep_reason)
            dep_results[dep_rel] = {
                "sha256_prefix": dep_prefix,
                "matches": dep_match,
                "reason": dep_reason,
            }

        # 4. 静态 AST 核对：不允许存在未在清单中声明并校验的本地依赖脚本
        if script_path.is_file() and script_path.suffix == ".py":
            discovered_locals, ast_errs = _collect_local_imported_files(script_path, skill_dir)
            reasons.extend(ast_errs)
            for local_rel in sorted(discovered_locals):
                if local_rel not in declared_dep_set:
                    reasons.append(f"undeclared_local_dependency:{local_rel}")
                    dep_results[local_rel] = {
                        "sha256_prefix": None,
                        "matches": False,
                        "reason": f"undeclared_local_dependency:{local_rel}",
                    }

        # 5. 核对声明的第三方 Python 模块（仅只读 find_spec，不执行模块代码）
        for mod_name in script_spec.get("python_modules", []):
            mod_str = str(mod_name).strip()
            if mod_str and importlib_util.find_spec(mod_str) is None:
                reasons.append(f"missing_python_dependency:{mod_str}")

    return {
        "skill_id": skill_id,
        "script": norm_script,
        "verified": len(reasons) == 0,
        "reasons": reasons,
        "source": source or None,
        "version_or_digest": version_or_digest or None,
        "read_only_scope": read_only_scope,
        "skill_md_sha256_prefix": skill_md_prefix or None,
        "skill_md_digest_matches": skill_md_match,
        "script_sha256_prefix": script_prefix,
        "script_digest_matches": script_match,
        "local_dependencies": dep_results,
        "static_import_scope": (
            "recursive_ast_local_modules_and_package_submodules_plus_dynamic_import_guard"
        ),
    }


def inspect_companion_skills(
    *,
    manifest_path: Path | None = None,
    skill_roots: list[Path] | None = None,
    category: str | None = None,
    redact_home: bool = True,
) -> dict[str, Any]:
    """根据受信清单只读盘点本机配套 Skill 可用性、SKILL.md 与可执行脚本/依赖核验状态."""
    manifest, manifest_source = load_manifest(manifest_path)
    roots, discovery_mode = resolve_skill_search_roots(skill_roots)

    items: list[dict[str, Any]] = []
    available_ids: list[str] = []

    for entry in manifest.get("companion_skills", []):
        if category and entry.get("category") != category:
            continue
        skill_id = str(entry["id"])
        skill_dir = _find_skill_dir(skill_id, roots)
        available = skill_dir is not None
        if available:
            available_ids.append(skill_id)

        ro_entrypoints = list(entry.get("entrypoints", {}).get("read_only", []))
        verified_ro_scripts: list[str] = []
        actual_digest: str | None = None
        digest_matches: bool | None = None
        entrypoint_verifications: dict[str, dict[str, Any]] = {}
        all_ro_verified: bool | None = None

        if skill_dir is not None:
            actual_digest, digest_matches = _check_skill_digest(
                skill_dir, str(entry.get("version_or_digest", ""))
            )
            for ep in ro_entrypoints:
                first_token = ep.split()[0]
                if (
                    first_token.endswith((".py", ".sh"))
                    and (skill_dir / first_token).is_file()
                    and first_token not in verified_ro_scripts
                ):
                    verified_ro_scripts.append(first_token)

            ro_ver_map = entry.get("read_only_verification")
            if isinstance(ro_ver_map, dict) and ro_ver_map:
                for rel_script in sorted(ro_ver_map.keys()):
                    entrypoint_verifications[rel_script] = verify_companion_entrypoint(
                        skill_id=skill_id,
                        skill_dir=skill_dir,
                        rel_script=rel_script,
                        manifest_entry=entry,
                    )
                all_ro_verified = all(v["verified"] for v in entrypoint_verifications.values())

        if not available:
            verification_state = "not_installed"
        elif digest_matches is False:
            verification_state = "installed_digest_mismatch"
        elif all_ro_verified is False:
            verification_state = "installed_script_unverified"
        elif all_ro_verified is True:
            verification_state = "installed_scripts_verified"
        elif verified_ro_scripts:
            verification_state = "installed_scripts_present"
        else:
            verification_state = "installed_doc_only"

        items.append(
            {
                "id": skill_id,
                "category": entry.get("category"),
                "available": available,
                "verification_state": verification_state,
                "skill_md_sha256_prefix": actual_digest,
                "skill_md_digest_matches_manifest": digest_matches,
                "all_read_only_scripts_verified": all_ro_verified,
                "entrypoint_verifications": entrypoint_verifications,
                "discovered_location": _display_path(skill_dir, redact_home=redact_home),
                "packaging_mode": entry.get("packaging_mode"),
                "license_basis": entry.get("license_basis"),
                "read_only_entrypoints": ro_entrypoints,
                "verified_read_only_scripts": verified_ro_scripts,
                "stateful_or_mutating_entrypoints": list(
                    entry.get("entrypoints", {}).get("stateful_or_mutating", [])
                ),
                "side_effects": entry.get("side_effects", {}),
                "native_fallbacks": list(entry.get("native_fallbacks", [])),
            }
        )

    return {
        "manifest_version": manifest.get("schema_version"),
        "manifest_source": manifest_source,
        "category_filter": category,
        "discovery_mode": discovery_mode,
        "searched_root_count": len(roots),
        "total_manifest_skills": len(items),
        "available_count": len(available_ids),
        "available_skills": available_ids,
        "skills": items,
    }


def _run_json_script(cmd: list[str], *, cwd: Path, timeout: int = 20) -> dict[str, Any]:
    """在禁写字节码环境下运行只读 JSON 脚本，并区分超时、非零退出、非法 JSON 与载荷报错."""
    safe_env = dict(os.environ)
    safe_env["PYTHONDONTWRITEBYTECODE"] = "1"
    safe_env["PYTHONUTF8"] = "1"
    safe_env["PYTHONIOENCODING"] = "utf-8"
    try:
        proc = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=safe_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "returncode": -1,
            "failure_kind": "timeout",
            "diagnostic": f"脚本执行超时（>{timeout}s）: {exc}",
            "payload": None,
        }
    except OSError as exc:
        return {
            "ok": False,
            "returncode": -1,
            "failure_kind": "spawn_error",
            "diagnostic": f"无法启动脚本: {exc}",
            "payload": None,
        }

    stdout = (proc.stdout or "").strip()
    stderr = (proc.stderr or "").strip()
    parsed: Any = None
    parse_error: str | None = None
    if stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError as exc:
            parse_error = f"JSON 解析失败: {exc}"

    if proc.returncode != 0:
        msg = stderr[:400] or (
            str(parsed.get("error")) if isinstance(parsed, dict) and parsed.get("error") else ""
        )
        return {
            "ok": False,
            "returncode": proc.returncode,
            "failure_kind": "nonzero_exit",
            "diagnostic": msg or f"退出码 {proc.returncode}",
            "payload": parsed,
        }

    if parsed is None:
        return {
            "ok": False,
            "returncode": proc.returncode,
            "failure_kind": "invalid_json",
            "diagnostic": parse_error or "stdout 为空，未返回有效 JSON",
            "payload": None,
        }

    if isinstance(parsed, dict):
        payload_status = str(parsed.get("status", "")).lower()
        has_error_field = bool(parsed.get("error"))
        if payload_status in ("error", "fail", "failed", "blocked") or has_error_field:
            return {
                "ok": False,
                "returncode": proc.returncode,
                "failure_kind": "payload_error",
                "diagnostic": str(parsed.get("error") or parsed.get("summary") or payload_status),
                "payload": parsed,
            }

    return {
        "ok": True,
        "returncode": proc.returncode,
        "failure_kind": None,
        "diagnostic": "",
        "payload": parsed,
    }


def _native_scan_workspace(workspace: Path) -> dict[str, list[str]]:
    """无配套 Skill 或配套脚本未通过核验/失败时的零写入原生工程发现."""
    keil_projects = sorted(
        p.resolve().as_posix() for p in workspace.rglob("*.uvprojx") if ".venv" not in p.parts
    )
    cmake_presets = sorted(
        p.parent.resolve().as_posix()
        for p in workspace.rglob("CMakePresets.json")
        if ".venv" not in p.parts
    )
    eide_projects = sorted(
        p.parents[1].resolve().as_posix()
        for p in workspace.rglob(".eide/eide.yml")
        if ".venv" not in p.parts
    )
    cube_ioc = sorted(
        p.resolve().as_posix() for p in workspace.rglob("*.ioc") if ".venv" not in p.parts
    )
    cubeide_cproject = sorted(
        p.parent.resolve().as_posix()
        for p in workspace.rglob(".cproject")
        if ".venv" not in p.parts
    )
    easyeda_projects = sorted(
        p.resolve().as_posix() for p in workspace.rglob("*.eprj3") if ".venv" not in p.parts
    )
    exported_netlists = sorted(
        p.resolve().as_posix() for p in workspace.rglob("*-sch.json") if ".venv" not in p.parts
    )
    return {
        "keil_projects": keil_projects,
        "cmake_preset_projects": cmake_presets,
        "eide_projects": eide_projects,
        "cubemx_ioc_files": cube_ioc,
        "cubeide_projects": cubeide_cproject,
        "easyeda_projects": easyeda_projects,
        "exported_netlists": exported_netlists,
    }


def _native_workflow_plan(workspace: Path, native: dict[str, list[str]]) -> dict[str, Any]:
    build_candidates: list[str] = []
    if native["keil_projects"]:
        build_candidates.append("keil")
    if native["cmake_preset_projects"]:
        build_candidates.append("gcc")
    if native["eide_projects"]:
        build_candidates.append("eide")
    if native["cubeide_projects"] or native["cubemx_ioc_files"]:
        build_candidates.append("cubeide_or_native_gcc")
    return {
        "status": "ok",
        "action": "native_plan",
        "details": {
            "workspace": workspace.as_posix(),
            "build_candidates": build_candidates,
            "keil_projects": native["keil_projects"],
            "gcc_projects": native["cmake_preset_projects"],
            "eide_projects": native["eide_projects"],
        },
    }


def _native_scan_serial_ports() -> dict[str, Any]:
    try:
        from serial.tools import list_ports  # type: ignore[import-untyped]

        ports = [
            {"device": p.device, "description": p.description, "hwid": p.hwid}
            for p in list_ports.comports()
        ]
        return {
            "ok": True,
            "backend": "native_fallback:pyserial",
            "result": {"ports": ports, "count": len(ports)},
            "diagnostic": "",
        }
    except (ImportError, OSError) as exc:  # pragma: no cover - defensive fallback
        return {
            "ok": False,
            "backend": "native_fallback:unavailable",
            "result": None,
            "diagnostic": str(exc),
        }


def discover_workspace_readonly(
    workspace: Path,
    *,
    manifest_path: Path | None = None,
    skill_roots: list[Path] | None = None,
    include_ports: bool = False,
    allow_fallback: bool = True,
    script_timeout: int = 20,
) -> dict[str, Any]:
    """严格只读地发现目标工作区的嵌入式工程、网表与可选串口，执行任何配套脚本前强制通过 V1 核验."""
    ws = workspace.resolve()
    if not ws.is_dir():
        raise FileNotFoundError(f"工作区目录不存在: {ws}")

    manifest, manifest_source = load_manifest(manifest_path)
    manifest_by_id = {str(s["id"]): s for s in manifest.get("companion_skills", [])}
    roots, discovery_mode = resolve_skill_search_roots(skill_roots)
    invoked: list[dict[str, Any]] = []
    native = _native_scan_workspace(ws)

    companion_attempted = 0
    companion_executed_count = 0
    companion_succeeded = 0
    companion_failed = 0
    pre_exec_blocked = 0
    fallbacks_used = 0
    unresolved_failures = 0
    unresolved_pre_exec_blocks = 0
    failed_backends: list[dict[str, Any]] = []

    def _record_companion_failure(
        *,
        skill_id: str,
        entrypoint: str,
        res: dict[str, Any],
        verification: dict[str, Any],
        companion_executed: bool,
        fallback_executed: bool,
        fallback_ok: bool,
        fallback_diag: str = "",
    ) -> dict[str, Any]:
        nonlocal companion_failed, pre_exec_blocked, fallbacks_used
        nonlocal unresolved_failures, unresolved_pre_exec_blocks
        companion_failed += 1
        if res["failure_kind"] == "pre_exec_verification_failed":
            pre_exec_blocked += 1
        if fallback_executed:
            fallbacks_used += 1
        effective_ok = fallback_executed and fallback_ok
        if not effective_ok:
            unresolved_failures += 1
            if res["failure_kind"] == "pre_exec_verification_failed":
                unresolved_pre_exec_blocks += 1
        entry = {
            "skill": skill_id,
            "entrypoint": entrypoint,
            "backend": (
                "native_fallback_after_companion_failure"
                if effective_ok
                else f"companion_skill:{skill_id}"
            ),
            "companion_attempted": True,
            "companion_executed": companion_executed,
            "companion_ok": False,
            "verification": verification,
            "failure_kind": res["failure_kind"],
            "diagnostic": res["diagnostic"],
            "fallback_executed": fallback_executed,
            "fallback_ok": fallback_ok if fallback_executed else None,
            "fallback_diagnostic": fallback_diag,
            "ok": effective_ok,
            "returncode": res["returncode"],
        }
        invoked.append(entry)
        failed_backends.append(
            {
                "skill": skill_id,
                "failure_kind": res["failure_kind"],
                "diagnostic": res["diagnostic"],
                "companion_executed": companion_executed,
                "verification_reasons": verification.get("reasons", []),
                "fallback_executed": fallback_executed,
                "fallback_ok": fallback_ok if fallback_executed else None,
            }
        )
        return entry

    def _run_verified_script(
        *,
        skill_id: str,
        skill_dir: Path,
        rel_script: str,
        cmd_args: list[str],
    ) -> tuple[dict[str, Any], dict[str, Any], bool]:
        """先执行 V1 强制核验；未通过时绝不调用 _run_json_script（执行次数 = 0）."""
        nonlocal companion_executed_count
        ver = verify_companion_entrypoint(
            skill_id=skill_id,
            skill_dir=skill_dir,
            rel_script=rel_script,
            manifest_entry=manifest_by_id.get(skill_id),
        )
        if not ver["verified"]:
            return (
                {
                    "ok": False,
                    "returncode": -2,
                    "failure_kind": "pre_exec_verification_failed",
                    "diagnostic": "; ".join(ver["reasons"]),
                    "payload": None,
                },
                ver,
                False,
            )
        companion_executed_count += 1
        res = _run_json_script(
            [sys.executable, "-B", str(skill_dir / rel_script), *cmd_args],
            cwd=ws,
            timeout=script_timeout,
        )
        return res, ver, True

    # 1. workflow_plan.py (read-only project/backend planner)
    workflow_dir = _find_skill_dir("workflow", roots)
    workflow_plan_data: dict[str, Any] | None = None
    if workflow_dir is not None:
        companion_attempted += 1
        res, ver, executed = _run_verified_script(
            skill_id="workflow",
            skill_dir=workflow_dir,
            rel_script="scripts/workflow_plan.py",
            cmd_args=["--workspace", str(ws), "--json"],
        )
        if res["ok"]:
            companion_succeeded += 1
            workflow_plan_data = res["payload"]
            invoked.append(
                {
                    "skill": "workflow",
                    "entrypoint": "scripts/workflow_plan.py --json",
                    "backend": "companion_skill:workflow",
                    "companion_attempted": True,
                    "companion_executed": executed,
                    "companion_ok": True,
                    "verification": ver,
                    "fallback_executed": False,
                    "ok": True,
                    "returncode": res["returncode"],
                }
            )
        else:
            if allow_fallback:
                workflow_plan_data = _native_workflow_plan(ws, native)
            _record_companion_failure(
                skill_id="workflow",
                entrypoint="scripts/workflow_plan.py --json",
                res=res,
                verification=ver,
                companion_executed=executed,
                fallback_executed=allow_fallback,
                fallback_ok=allow_fallback,
            )
    else:
        workflow_plan_data = _native_workflow_plan(ws, native)
        invoked.append(
            {
                "skill": "workflow",
                "entrypoint": "native_scan",
                "backend": "native_fallback",
                "companion_attempted": False,
                "companion_executed": False,
                "companion_ok": None,
                "fallback_executed": False,
                "ok": True,
                "returncode": 0,
            }
        )

    # 2. keil / gcc / eide read-only scanners
    scanner_specs = [
        ("keil", "scripts/keil_project.py", ["scan", "--root", str(ws), "--json"], "keil_projects"),
        (
            "gcc",
            "scripts/gcc_project.py",
            ["scan", "--root", str(ws), "--json"],
            "cmake_preset_projects",
        ),
        ("eide", "scripts/eide_project.py", ["scan", "--root", str(ws), "--json"], "eide_projects"),
    ]
    scanner_results: dict[str, Any] = {}
    for skill_id, rel_script, extra_args, fallback_key in scanner_specs:
        sdir = _find_skill_dir(skill_id, roots)
        native_payload = {"projects": native[fallback_key], "count": len(native[fallback_key])}
        if sdir is not None:
            companion_attempted += 1
            res, ver, executed = _run_verified_script(
                skill_id=skill_id,
                skill_dir=sdir,
                rel_script=rel_script,
                cmd_args=extra_args,
            )
            if res["ok"]:
                companion_succeeded += 1
                invoked.append(
                    {
                        "skill": skill_id,
                        "entrypoint": f"{rel_script} scan --json",
                        "backend": f"companion_skill:{skill_id}",
                        "companion_attempted": True,
                        "companion_executed": executed,
                        "companion_ok": True,
                        "verification": ver,
                        "fallback_executed": False,
                        "ok": True,
                        "returncode": res["returncode"],
                    }
                )
                scanner_results[skill_id] = {
                    "backend": f"companion_skill:{skill_id}",
                    "ok": True,
                    "result": res["payload"],
                }
            else:
                _record_companion_failure(
                    skill_id=skill_id,
                    entrypoint=f"{rel_script} scan --json",
                    res=res,
                    verification=ver,
                    companion_executed=executed,
                    fallback_executed=allow_fallback,
                    fallback_ok=allow_fallback,
                )
                scanner_results[skill_id] = {
                    "backend": (
                        "native_fallback_after_companion_failure"
                        if allow_fallback
                        else f"companion_skill:{skill_id}"
                    ),
                    "ok": allow_fallback,
                    "companion_error": {
                        "failure_kind": res["failure_kind"],
                        "diagnostic": res["diagnostic"],
                        "returncode": res["returncode"],
                        "companion_executed": executed,
                    },
                    "result": native_payload if allow_fallback else res["payload"],
                }
        else:
            invoked.append(
                {
                    "skill": skill_id,
                    "entrypoint": "native_scan",
                    "backend": "native_fallback",
                    "companion_attempted": False,
                    "companion_executed": False,
                    "companion_ok": None,
                    "fallback_executed": False,
                    "ok": True,
                    "returncode": 0,
                }
            )
            scanner_results[skill_id] = {
                "backend": "native_fallback",
                "ok": True,
                "result": native_payload,
            }

    # 3. Optional read-only serial port enumeration (OS metadata only; never opens ports)
    ports_info: dict[str, Any] | None = None
    if include_ports:
        serial_dir = _find_skill_dir("serial", roots)
        if serial_dir is not None:
            companion_attempted += 1
            res, ver, executed = _run_verified_script(
                skill_id="serial",
                skill_dir=serial_dir,
                rel_script="scripts/serial_scan.py",
                cmd_args=["--json"],
            )
            if res["ok"]:
                companion_succeeded += 1
                invoked.append(
                    {
                        "skill": "serial",
                        "entrypoint": "scripts/serial_scan.py --json",
                        "backend": "companion_skill:serial",
                        "companion_attempted": True,
                        "companion_executed": executed,
                        "companion_ok": True,
                        "verification": ver,
                        "fallback_executed": False,
                        "ok": True,
                        "returncode": res["returncode"],
                    }
                )
                ports_info = {
                    "backend": "companion_skill:serial",
                    "ok": True,
                    "result": res["payload"],
                }
            else:
                fb = _native_scan_serial_ports() if allow_fallback else None
                fb_ok = bool(fb and fb["ok"])
                _record_companion_failure(
                    skill_id="serial",
                    entrypoint="scripts/serial_scan.py --json",
                    res=res,
                    verification=ver,
                    companion_executed=executed,
                    fallback_executed=allow_fallback,
                    fallback_ok=fb_ok,
                    fallback_diag=fb["diagnostic"] if fb else "",
                )
                ports_info = {
                    "backend": (
                        "native_fallback_after_companion_failure"
                        if fb_ok
                        else "companion_skill:serial"
                    ),
                    "ok": fb_ok,
                    "companion_error": {
                        "failure_kind": res["failure_kind"],
                        "diagnostic": res["diagnostic"],
                        "returncode": res["returncode"],
                        "companion_executed": executed,
                    },
                    "result": fb["result"] if fb_ok and fb else res["payload"],
                }
        else:
            fb = _native_scan_serial_ports()
            if not fb["ok"]:
                unresolved_failures += 1
            invoked.append(
                {
                    "skill": "serial",
                    "entrypoint": "serial.tools.list_ports",
                    "backend": fb["backend"],
                    "companion_attempted": False,
                    "companion_executed": False,
                    "companion_ok": None,
                    "fallback_executed": False,
                    "ok": fb["ok"],
                    "returncode": 0 if fb["ok"] else 1,
                }
            )
            ports_info = {
                "backend": fb["backend"],
                "ok": fb["ok"],
                "result": fb["result"],
            }

    return {
        "workspace": ws.as_posix(),
        "manifest_source": manifest_source,
        "discovery_mode": discovery_mode,
        "read_only": True,
        "bytecode_disabled": True,
        "allow_fallback": allow_fallback,
        "summary": {
            "companion_attempted": companion_attempted,
            "companion_executed": companion_executed_count,
            "companion_succeeded": companion_succeeded,
            "companion_failed": companion_failed,
            "pre_exec_blocked": pre_exec_blocked,
            "fallbacks_used": fallbacks_used,
            "unresolved_failures": unresolved_failures,
            "unresolved_pre_exec_blocks": unresolved_pre_exec_blocks,
            "failed_backends": failed_backends,
        },
        "invoked_backends": invoked,
        "workflow_plan": workflow_plan_data,
        "scanners": scanner_results,
        "native_artifacts": {
            "cubemx_ioc_files": native["cubemx_ioc_files"],
            "cubeide_projects": native["cubeide_projects"],
            "easyeda_projects": native["easyeda_projects"],
            "exported_netlists": native["exported_netlists"],
        },
        "serial_ports": ports_info,
    }
