"""三档权限信封协议与 SHA-256 状态哈希链门禁.

所有暴露给宿主大模型的 CLI 脚本统一通过本模块落盘与校验阶段产物，确保：
1. 硬事实 (hard_fact) 具有规范化 SHA-256 摘要，篡改任意数值立即失效；
2. 门禁动作 (gated_action) 强制校验前置阶段产物真实存在、哈希一致且状态为 PASS。
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

OutputTier = Literal["hard_fact", "legal_candidates", "gated_action"]
StageStatus = Literal["PASS", "CONDITIONAL_PASS", "BLOCKED", "FAIL"]


class GateViolationError(RuntimeError):
    """当前置阶段缺失、状态未通过或产物被篡改时抛出."""


def canonical_sha256(payload: dict[str, Any]) -> str:
    """计算剥离 artifact_sha256 字段后的规范化 JSON SHA-256."""
    clean = {k: v for k, v in payload.items() if k != "artifact_sha256"}
    encoded = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


def build_envelope(
    *,
    stage: str,
    tier: OutputTier,
    status: StageStatus,
    data: dict[str, Any],
    upstream_hashes: dict[str, str] | None = None,
    warnings: list[str] | None = None,
) -> dict[str, Any]:
    """构造统一的三档权限 JSON 信封."""
    envelope: dict[str, Any] = {
        "schema_version": "schfirm.v1",
        "stage": stage,
        "tier": tier,
        "status": status,
        "timestamp_utc": datetime.now(UTC).isoformat(),
        "upstream_hashes": upstream_hashes or {},
        "warnings": warnings or [],
        "data": data,
    }
    envelope["artifact_sha256"] = canonical_sha256(envelope)
    return envelope


def write_stage_artifact(path: Path, envelope: dict[str, Any]) -> str:
    """以强制 LF 换行写入阶段产物 JSON 并返回其 SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    expected_sha = canonical_sha256(envelope)
    envelope["artifact_sha256"] = expected_sha
    text = json.dumps(envelope, ensure_ascii=False, indent=2) + "\n"
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    return expected_sha


@dataclass(frozen=True)
class VerifiedArtifact:
    stage: str
    status: StageStatus
    artifact_sha256: str
    envelope: dict[str, Any]


def verify_upstream_artifact(
    path: Path,
    *,
    expected_stage: str,
    allowed_statuses: tuple[StageStatus, ...] = ("PASS", "CONDITIONAL_PASS"),
) -> VerifiedArtifact:
    """校验前置阶段产物：文件存在、哈希未被篡改、阶段名匹配且状态合法."""
    if not path.exists():
        raise GateViolationError(f"缺少前置阶段产物 [{expected_stage}]: 文件不存在 ({path})")

    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise GateViolationError(f"前置阶段产物 [{expected_stage}] JSON 损坏: {exc}") from exc

    recorded_sha = envelope.get("artifact_sha256")
    computed_sha = canonical_sha256(envelope)
    if not recorded_sha or recorded_sha != computed_sha:
        raise GateViolationError(
            f"前置阶段产物 [{expected_stage}] 哈希校验失败 (疑似手工或模型篡改): "
            f"recorded={recorded_sha}, computed={computed_sha}"
        )

    actual_stage = envelope.get("stage")
    if actual_stage != expected_stage:
        raise GateViolationError(
            f"阶段类型不匹配: 期望 '{expected_stage}', 实际 '{actual_stage}'"
        )

    status = envelope.get("status")
    if status not in allowed_statuses:
        raise GateViolationError(
            f"前置阶段 [{expected_stage}] 未通过门禁 (status={status}，允许集合={allowed_statuses})，拒绝跳步执行"
        )

    return VerifiedArtifact(
        stage=actual_stage,
        status=status,
        artifact_sha256=computed_sha,
        envelope=envelope,
    )
