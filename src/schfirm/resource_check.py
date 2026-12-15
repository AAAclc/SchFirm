"""轻量级确定性 MCU 资源冲突校验器（M2 §2.1 & P0-3）.

设计边界：
1. 仅对已核验官方手册约束的芯片提供精确规则核对（当前已核验：STM32F103C8T6，依据 ST RM0008 & DS5319）；
2. 未经核验的芯片绝不自动继承相似型号规则，一律返回 BLOCKED 与明确覆盖缺口；
3. 统一校验独立 GPIO、EXTI、外设引脚与软件片选的封装合法性；
4. 同一外设实例在同一启用时段内的多条拆分声明先合并再做整组复用校验，杜绝拆分绕过；
5. 对芯片明确不存在的标准外设编号（如 STM32F103C8T6 上的 USART99）报冲突，
   对库外自定义外设明确列出覆盖范围缺口，禁止无条件 PASS；
6. 精准区分真实同时冲突与合法正常场景（分时复用、未启用 DMA、软件片选、模块内部上拉未知），零误报。
"""

from __future__ import annotations

import itertools
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

FindingSeverity = Literal["conflict", "unknown", "advisory"]

_STD_PERIPH_PREFIX_RE = re.compile(r"^(USART|UART|I2C|SPI|CAN|TIM|ADC|DAC)\d+$")
_BOOT0_SAFE_RE = re.compile(r"^(pulled_down_\d+(?:k\d*|ohm|r\d*)?|gnd_(?:direct|tied|jumper|strap))$")
_BOOT0_UNKNOWN_TOKENS = ("unknown", "unverified", "unspecified", "tbd", "maybe", "?")


def _norm_opt_str(val: Any) -> str | None:
    if val is None:
        return None
    text = str(val).strip()
    return text or None

# ST RM0008 Rev 21 & DS5319 (STM32F103x8/B Medium-density LQFP48) 已核验子集约束
STM32F103C8T6_PROFILE: dict[str, Any] = {
    "mcu": "STM32F103C8T6",
    "package": "LQFP48",
    "reference_manual": (
        "ST RM0008 Rev 21 (§9.3 AFIO remap, §10.2.5 EXTI, §13.3.7 DMA1 Table 78) & DS5319 Table 5"
    ),
    "valid_gpio_pins": {
        *(f"PA{i}" for i in range(16)),
        *(f"PB{i}" for i in range(16)),
        "PC13",
        "PC14",
        "PC15",
        "PD0",
        "PD1",
    },
    "debug_swd_pins": {"PA13", "PA14"},
    "debug_jtag_extra_pins": {"PA15", "PB3", "PB4"},
    "peripheral_pin_groups": {
        "USART1": [
            {"remap": "default", "TX": "PA9", "RX": "PA10"},
            {"remap": "remap", "TX": "PB6", "RX": "PB7"},
        ],
        "USART2": [
            {"remap": "default", "TX": "PA2", "RX": "PA3"},
        ],
        "USART3": [
            {"remap": "default", "TX": "PB10", "RX": "PB11"},
        ],
        "I2C1": [
            {"remap": "default", "SCL": "PB6", "SDA": "PB7"},
            {"remap": "remap", "SCL": "PB8", "SDA": "PB9"},
        ],
        "I2C2": [
            {"remap": "default", "SCL": "PB10", "SDA": "PB11"},
        ],
        "SPI1": [
            {"remap": "default", "NSS": "PA4", "SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"},
            {"remap": "remap", "NSS": "PA15", "SCK": "PB3", "MISO": "PB4", "MOSI": "PB5"},
        ],
        "SPI2": [
            {"remap": "default", "NSS": "PB12", "SCK": "PB13", "MISO": "PB14", "MOSI": "PB15"},
        ],
        "CAN1": [
            {"remap": "default", "RX": "PA11", "TX": "PA12"},
            {"remap": "remap1", "RX": "PB8", "TX": "PB9"},
        ],
        "TIM1": [
            {"remap": "default", "CH1": "PA8", "CH2": "PA9", "CH3": "PA10", "CH4": "PA11"},
        ],
        "TIM2": [
            {"remap": "default", "CH1": "PA0", "CH2": "PA1", "CH3": "PA2", "CH4": "PA3"},
            {"remap": "partial1", "CH1": "PA15", "CH2": "PB3", "CH3": "PA2", "CH4": "PA3"},
            {"remap": "partial2", "CH1": "PA0", "CH2": "PA1", "CH3": "PB10", "CH4": "PB11"},
            {"remap": "full", "CH1": "PA15", "CH2": "PB3", "CH3": "PB10", "CH4": "PB11"},
        ],
        "TIM3": [
            {"remap": "default", "CH1": "PA6", "CH2": "PA7", "CH3": "PB0", "CH4": "PB1"},
            {"remap": "partial", "CH1": "PB4", "CH2": "PB5", "CH3": "PB0", "CH4": "PB1"},
        ],
        "TIM4": [
            {"remap": "default", "CH1": "PB6", "CH2": "PB7", "CH3": "PB8", "CH4": "PB9"},
        ],
        "ADC1": [
            {
                "remap": "default",
                "IN0": "PA0",
                "IN1": "PA1",
                "IN2": "PA2",
                "IN3": "PA3",
                "IN4": "PA4",
                "IN5": "PA5",
                "IN6": "PA6",
                "IN7": "PA7",
                "IN8": "PB0",
                "IN9": "PB1",
            },
        ],
        "ADC2": [
            {
                "remap": "default",
                "IN0": "PA0",
                "IN1": "PA1",
                "IN2": "PA2",
                "IN3": "PA3",
                "IN4": "PA4",
                "IN5": "PA5",
                "IN6": "PA6",
                "IN7": "PA7",
                "IN8": "PB0",
                "IN9": "PB1",
            },
        ],
    },
    "dma1_requests": {
        "ADC1": "DMA1_Channel1",
        "TIM2_CH3": "DMA1_Channel1",
        "TIM4_CH1": "DMA1_Channel1",
        "SPI1_RX": "DMA1_Channel2",
        "USART3_TX": "DMA1_Channel2",
        "TIM1_CH1": "DMA1_Channel2",
        "TIM2_UP": "DMA1_Channel2",
        "TIM3_CH3": "DMA1_Channel2",
        "SPI1_TX": "DMA1_Channel3",
        "USART3_RX": "DMA1_Channel3",
        "TIM1_CH2": "DMA1_Channel3",
        "TIM3_CH4": "DMA1_Channel3",
        "TIM3_UP": "DMA1_Channel3",
        "SPI2_RX": "DMA1_Channel4",
        "USART1_TX": "DMA1_Channel4",
        "I2C2_TX": "DMA1_Channel4",
        "TIM1_CH4": "DMA1_Channel4",
        "TIM4_CH2": "DMA1_Channel4",
        "SPI2_TX": "DMA1_Channel5",
        "USART1_RX": "DMA1_Channel5",
        "I2C2_RX": "DMA1_Channel5",
        "TIM1_UP": "DMA1_Channel5",
        "TIM2_CH1": "DMA1_Channel5",
        "TIM4_CH3": "DMA1_Channel5",
        "USART2_RX": "DMA1_Channel6",
        "I2C1_TX": "DMA1_Channel6",
        "TIM1_CH3": "DMA1_Channel6",
        "TIM3_CH1": "DMA1_Channel6",
        "USART2_TX": "DMA1_Channel7",
        "I2C1_RX": "DMA1_Channel7",
        "TIM2_CH2": "DMA1_Channel7",
        "TIM2_CH4": "DMA1_Channel7",
        "TIM4_UP": "DMA1_Channel7",
    },
}

VERIFIED_MCU_PROFILES: dict[str, dict[str, Any]] = {
    "STM32F103C8T6": STM32F103C8T6_PROFILE,
    "STM32F103C8Tx": STM32F103C8T6_PROFILE,
    "STM32F103CBT6": STM32F103C8T6_PROFILE,
}


@dataclass(frozen=True)
class ResourceFinding:
    code: str
    severity: FindingSeverity
    resource: str
    detail: str
    evidence_ref: str

    def to_dict(self) -> dict[str, str]:
        return {
            "code": self.code,
            "severity": self.severity,
            "resource": self.resource,
            "detail": self.detail,
            "evidence_ref": self.evidence_ref,
        }


@dataclass
class ResourceCheckResult:
    mcu: str
    verified_profile: bool
    reference_manual: str | None
    findings: list[ResourceFinding] = field(default_factory=list)
    coverage_gaps: list[str] = field(default_factory=list)
    checked_scope: dict[str, Any] = field(default_factory=dict)

    @property
    def conflict_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "conflict")

    @property
    def unknown_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "unknown")

    def to_dict(self) -> dict[str, Any]:
        return {
            "mcu": self.mcu,
            "verified_profile": self.verified_profile,
            "reference_manual": self.reference_manual,
            "conflict_count": self.conflict_count,
            "unknown_count": self.unknown_count,
            "findings": [f.to_dict() for f in self.findings],
            "coverage_gaps": list(self.coverage_gaps),
            "checked_scope": dict(self.checked_scope),
        }


def _exti_line_of(pin: str) -> int | None:
    if len(pin) >= 3 and pin[0] == "P" and pin[1].isalpha() and pin[2:].isdigit():
        idx = int(pin[2:])
        if 0 <= idx <= 15:
            return idx
    return None


def _is_mutually_exclusive(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """仅当两条声明明确属于同一互斥分时组时才判定互斥；常驻(None)与分组或不同组名均可能同时有效."""
    ga = a.get("time_shared_group")
    gb = b.get("time_shared_group")
    if not (ga and gb and ga == gb):
        return False
    sa = a.get("time_shared_slot")
    sb = b.get("time_shared_slot")
    # 若显式提供 slot，同组同 slot 表示同一时刻激活（不互斥），不同 slot 才互斥
    if sa is not None and sb is not None:
        return sa != sb
    return True


def _same_instance_mutually_exclusive(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """同一外设实例的两条声明仅当同属一分时组且显式声明了不同 time_shared_slot 时才互斥."""
    ga = a.get("time_shared_group")
    gb = b.get("time_shared_group")
    sa = a.get("time_shared_slot")
    sb = b.get("time_shared_slot")
    return bool(ga and gb and ga == gb and sa is not None and sb is not None and sa != sb)


def _maximal_coactive_groups(decls: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """计算同一外设实例的极大同时有效声明集.

    由于互斥关系仅存在于“同一非空 time_shared_group 且显式声明不同非空 time_shared_slot”的声明之间，
    兼容图精确等价于常驻公共前缀（无 group、无 slot、或组内仅含单一 slot 的全部声明）与各多槽位分时组的完全多部连接图，
    直接按笛卡尔积构造全部极大团，避免在大量单槽混合分组下的指数回溯退化。
    """
    if not decls:
        return []

    always_active: list[dict[str, Any]] = []
    grouped_slots: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for decl in decls:
        grp = decl.get("time_shared_group")
        slot = decl.get("time_shared_slot")
        if not grp or slot is None:
            always_active.append(decl)
        else:
            grouped_slots.setdefault(str(grp), {}).setdefault(str(slot), []).append(decl)

    multi_slot_choices: list[list[list[dict[str, Any]]]] = []
    for grp in sorted(grouped_slots):
        slots_map = grouped_slots[grp]
        if len(slots_map) <= 1:
            for slot_name in sorted(slots_map):
                always_active.extend(slots_map[slot_name])
        else:
            multi_slot_choices.append([slots_map[slot_name] for slot_name in sorted(slots_map)])

    if not multi_slot_choices:
        return [always_active]

    return [
        [*always_active, *(decl for branch in combo for decl in branch)]
        for combo in itertools.product(*multi_slot_choices)
    ]


class _ObjectWithDuplicateKeys(dict[str, Any]):
    """保留 JSON 对象的原始键值对，供引脚占用检查逐项读取。"""

    def __init__(self, pairs: list[tuple[str, Any]]) -> None:
        super().__init__(pairs)
        self.pairs = pairs


def _parse_signal_pin_mapping(
    raw_mapping: dict[str, Any],
) -> tuple[dict[str, list[str]], list[tuple[str, list[str], list[str]]]]:
    """解析引脚字典：在 strip 归一化前保留全部原始键与物理引脚，消除键顺序依赖."""
    raw_keys_by_sig: dict[str, list[str]] = {}
    pins_by_sig: dict[str, list[str]] = {}
    items = (
        raw_mapping.pairs if isinstance(raw_mapping, _ObjectWithDuplicateKeys) else raw_mapping.items()
    )
    for raw_k, raw_v in items:
        k_str = str(raw_k)
        norm_sig = k_str.strip()
        pin_str = str(raw_v).strip()
        raw_keys_by_sig.setdefault(norm_sig, []).append(k_str)
        pins_by_sig.setdefault(norm_sig, []).append(pin_str)

    sig_to_pins: dict[str, list[str]] = {}
    key_collisions: list[tuple[str, list[str], list[str]]] = []
    for norm_sig in sorted(pins_by_sig):
        unique_pins = sorted(set(pins_by_sig[norm_sig]))
        sig_to_pins[norm_sig] = unique_pins
        if len(raw_keys_by_sig[norm_sig]) > 1:
            key_collisions.append((norm_sig, sorted(raw_keys_by_sig[norm_sig]), unique_pins))
    return sig_to_pins, key_collisions


def check_mcu_resources(spec: dict[str, Any]) -> ResourceCheckResult:
    """对明确的资源分配字典执行确定性冲突核查（统一封装校验 + 同实例合并校验）."""
    mcu = str(spec.get("mcu") or "").strip()
    profile = VERIFIED_MCU_PROFILES.get(mcu)
    if profile is None:
        return ResourceCheckResult(
            mcu=mcu or "<missing>",
            verified_profile=False,
            reference_manual=None,
            coverage_gaps=[
                f"芯片 '{mcu or '<missing>'}' 未在已核验规则库中；禁止自动继承相似芯片约束，请查阅对应官方参考手册人工核对。"
            ],
        )

    res = ResourceCheckResult(
        mcu=mcu,
        verified_profile=True,
        reference_manual=profile["reference_manual"],
    )
    ref = profile["reference_manual"]
    valid_pins: set[str] = profile["valid_gpio_pins"]
    pin_groups: dict[str, list[dict[str, str]]] = profile["peripheral_pin_groups"]
    dma_map: dict[str, str] = profile["dma1_requests"]

    pin_owners: dict[str, list[dict[str, Any]]] = {}
    seen_finding_keys: set[tuple[str, str, str]] = set()

    def _add_unique_finding(finding: ResourceFinding) -> None:
        key = (finding.code, finding.resource, finding.detail)
        if key not in seen_finding_keys:
            seen_finding_keys.add(key)
            res.findings.append(finding)

    # 1. 收集所有已启用的外设声明（按 instance 分组，再按极大同时有效集合并核查）
    periph_decls_by_instance: dict[str, list[dict[str, Any]]] = {}
    checked_hw_periphs: list[str] = []
    unverified_empty_periphs: list[str] = []
    pin_only_custom_periphs: list[str] = []

    for periph in spec.get("peripherals", []):
        if periph.get("enabled", True) is False:
            continue
        pname = str(periph.get("instance") or periph.get("name") or "").strip()
        ts_key = _norm_opt_str(periph.get("time_shared_group"))
        slot_key = _norm_opt_str(periph.get("time_shared_slot"))
        kind = str(periph.get("kind") or "hardware").strip().lower()
        mappings = {}
        for field_name in ("pins", "software_cs_pins"):
            mapping = periph.get(field_name, {})
            if not isinstance(mapping, dict):
                _add_unique_finding(
                    ResourceFinding(
                        code="invalid_signal_pin_mapping",
                        severity="conflict",
                        resource=f"{pname}.{field_name}",
                        detail=f"外设 {pname} 的 {field_name} 必须是信号名到引脚的 JSON 对象。",
                        evidence_ref=ref,
                    )
                )
                mapping = {}
            mappings[field_name] = _parse_signal_pin_mapping(mapping)
        pins_multi, hw_key_collisions = mappings["pins"]
        sw_cs_multi, cs_key_collisions = mappings["software_cs_pins"]

        for norm_sig, raw_keys, mapped_pins in hw_key_collisions:
            _add_unique_finding(
                ResourceFinding(
                    code="ambiguous_signal_key_after_normalization",
                    severity="conflict",
                    resource=f"{pname}.{norm_sig}",
                    detail=(
                        f"外设 {pname} 的 pins 存在去空白后同名的冲突键 {raw_keys}（映射引脚: {mapped_pins}），"
                        "禁止按字典键顺序静默覆盖。"
                    ),
                    evidence_ref=ref,
                )
            )
        for norm_sig, raw_keys, mapped_pins in cs_key_collisions:
            _add_unique_finding(
                ResourceFinding(
                    code="ambiguous_signal_key_after_normalization",
                    severity="conflict",
                    resource=f"{pname}.SW_CS.{norm_sig}",
                    detail=(
                        f"外设 {pname} 的 software_cs_pins 存在去空白后同名的冲突键 {raw_keys}（映射引脚: {mapped_pins}），"
                        "禁止按字典键顺序静默覆盖。"
                    ),
                    evidence_ref=ref,
                )
            )

        for source, owner_prefix, sig_multi in (
            ("hardware", pname, pins_multi),
            ("software_cs", f"{pname}.SW_CS", sw_cs_multi),
        ):
            for sig, pin_list in sig_multi.items():
                for pin_str in pin_list:
                    if pin_str not in valid_pins:
                        _add_unique_finding(
                            ResourceFinding(
                                code="invalid_package_pin",
                                severity="conflict",
                                resource=f"{owner_prefix}.{sig}={pin_str}",
                                detail=(
                                    f"引脚 {pin_str} 不属于 {profile['mcu']} ({profile['package']}) 可用 GPIO。"
                                ),
                                evidence_ref=ref,
                            )
                        )
                    else:
                        pin_owners.setdefault(pin_str, []).append(
                            {
                                "owner": f"{owner_prefix}.{sig}",
                                "signal_id": (source, pname, sig),
                                "time_shared_group": ts_key,
                                "time_shared_slot": slot_key,
                            }
                        )

        # 上拉状态检查
        pullup_state = periph.get("pullup_status")
        if pullup_state == "confirmed_floating":
            _add_unique_finding(
                ResourceFinding(
                    code="missing_required_pullup",
                    severity="conflict",
                    resource=pname,
                    detail=f"外设 {pname} 已确认缺少必需上拉电阻且外部模块无上拉。",
                    evidence_ref=ref,
                )
            )
        elif pullup_state == "module_internal_unknown":
            _add_unique_finding(
                ResourceFinding(
                    code="unknown_module_internal_pullup",
                    severity="unknown",
                    resource=pname,
                    detail=f"外设 {pname} 板载上拉未装/选焊，外接模块内部上拉未知，须实物确认（不判为必然冲突）。",
                    evidence_ref=ref,
                )
            )

        periph_decls_by_instance.setdefault(pname, []).append(
            {
                "instance": pname,
                "time_shared_group": ts_key,
                "time_shared_slot": slot_key,
                "kind": kind,
                "pins_multi": pins_multi,
                "sw_cs_multi": sw_cs_multi,
            }
        )

    # 对每个外设实例的所有“可能同时有效”极大声明组合执行合并与整组复用合法性检查
    for pname, decls in sorted(periph_decls_by_instance.items()):
        coactive_sets = _maximal_coactive_groups(decls)
        for active_set in coactive_sets:
            kinds = sorted({d["kind"] for d in active_set})
            kind = "hardware" if "hardware" in kinds else kinds[0]
            merged_pins_multi: dict[str, set[str]] = {}
            merged_pins_decl_count: dict[str, int] = {}
            merged_sw_cs_multi: dict[str, set[str]] = {}
            has_signal_conflict = False

            for decl in active_set:
                for sig, pin_list in sorted(decl["pins_multi"].items()):
                    merged_pins_decl_count[sig] = merged_pins_decl_count.get(sig, 0) + 1
                    merged_pins_multi.setdefault(sig, set()).update(pin_list)
                for cs_sig, pin_list in sorted(decl["sw_cs_multi"].items()):
                    merged_sw_cs_multi.setdefault(cs_sig, set()).update(pin_list)

            merged_pins: dict[str, str] = {}
            for sig in sorted(merged_pins_multi):
                all_pins = sorted(merged_pins_multi[sig])
                if len(all_pins) > 1:
                    has_signal_conflict = True
                    for p_a, p_b in itertools.combinations(all_pins, 2):
                        _add_unique_finding(
                            ResourceFinding(
                                code="duplicate_peripheral_signal_conflict",
                                severity="conflict",
                                resource=f"{pname}.{sig}",
                                detail=(
                                    f"同一外设实例 {pname} 的信号 {sig} 在可能同时有效的声明中被分别分配到"
                                    f"不同引脚 {p_a} 与 {p_b}。"
                                ),
                                evidence_ref=ref,
                            )
                        )
                else:
                    pin_only = all_pins[0]
                    merged_pins[sig] = pin_only
                    if merged_pins_decl_count.get(sig, 0) > 1:
                        _add_unique_finding(
                            ResourceFinding(
                                code="duplicate_signal_declaration",
                                severity="advisory",
                                resource=f"{pname}.{sig}",
                                detail=f"外设 {pname}.{sig}={pin_only} 存在重复声明（已按同一信号合并）。",
                                evidence_ref=ref,
                            )
                        )

            for cs_sig in sorted(merged_sw_cs_multi):
                all_cs_pins = sorted(merged_sw_cs_multi[cs_sig])
                if len(all_cs_pins) > 1:
                    for p_a, p_b in itertools.combinations(all_cs_pins, 2):
                        _add_unique_finding(
                            ResourceFinding(
                                code="duplicate_software_cs_signal_conflict",
                                severity="conflict",
                                resource=f"{pname}.SW_CS.{cs_sig}",
                                detail=(
                                    f"同一外设实例 {pname} 的软件片选 {cs_sig} 在可能同时有效的声明中被分别分配到"
                                    f"不同引脚 {p_a} 与 {p_b}。"
                                ),
                                evidence_ref=ref,
                            )
                        )

            # 在同时有效声明集上统一校验软硬件信号同名碰撞（覆盖单条声明与跨多条拆分声明）
            for collided_sig in sorted(set(merged_pins_multi) & set(merged_sw_cs_multi)):
                hw_str = ",".join(sorted(merged_pins_multi[collided_sig]))
                cs_str = ",".join(sorted(merged_sw_cs_multi[collided_sig]))
                _add_unique_finding(
                    ResourceFinding(
                        code="software_cs_signal_name_collision",
                        severity="conflict",
                        resource=f"{pname}.{collided_sig}",
                        detail=(
                            f"外设 {pname} 在同时有效声明中的 software_cs_pins 键名 '{collided_sig}' 与硬件信号同名"
                            f"（pins={hw_str}, software_cs={cs_str}），禁止同名覆盖或拆分声明绕过冲突检查。"
                        ),
                        evidence_ref=ref,
                    )
                )

            if pname in pin_groups:
                if not merged_pins:
                    unverified_empty_periphs.append(pname)
                    gap_msg = f"外设 '{pname}' 未声明任何硬件引脚映射（pins 为空），未能核查其复用方案。"
                    if gap_msg not in res.coverage_gaps:
                        res.coverage_gaps.append(gap_msg)
                    continue
                checked_hw_periphs.append(pname)
                if has_signal_conflict:
                    continue
                candidates = pin_groups[pname]
                # 首先检查是否包含该外设硬件表中根本不存在的信号名（如 USART1.NSS）
                known_signals = {k for grp in candidates for k in grp if k != "remap"}
                unsupported_sigs = sorted(s for s in merged_pins if s not in known_signals)
                if unsupported_sigs:
                    _add_unique_finding(
                        ResourceFinding(
                            code="unsupported_signal_on_peripheral",
                            severity="conflict",
                            resource=f"{pname}.{','.join(unsupported_sigs)}",
                            detail=(
                                f"外设 {pname} 声明了 {profile['mcu']} 该外设规则表中不存在的信号 "
                                f"{unsupported_sigs}（合法信号集合: {sorted(known_signals)}）。"
                            ),
                            evidence_ref=ref,
                        )
                    )
                    continue

                matched_group = None
                for grp in candidates:
                    if all(grp.get(sig) == pin for sig, pin in merged_pins.items()):
                        matched_group = grp["remap"]
                        break
                if matched_group is None:
                    _add_unique_finding(
                        ResourceFinding(
                            code="illegal_peripheral_remap_group",
                            severity="conflict",
                            resource=pname,
                            detail=(
                                f"外设 {pname} 合并引脚组合 {dict(sorted(merged_pins.items()))} 不匹配 "
                                f"{profile['mcu']} 任何合法整组复用方案（合法组合: {candidates}）。"
                            ),
                            evidence_ref=ref,
                        )
                    )
            elif kind in ("software", "custom_gpio"):
                pin_only_custom_periphs.append(pname)
            elif _STD_PERIPH_PREFIX_RE.match(pname):
                _add_unique_finding(
                    ResourceFinding(
                        code="unsupported_peripheral_on_mcu",
                        severity="conflict",
                        resource=pname,
                        detail=(
                            f"标准外设实例 '{pname}' 在 {profile['mcu']} ({profile['package']}) 上不存在"
                            "或未纳入硬件外设表，不可分配。"
                        ),
                        evidence_ref=ref,
                    )
                )
            else:
                pin_only_custom_periphs.append(pname)
                gap_msg = (
                    f"外设 '{pname}' 不在 {profile['mcu']} 硬件复用规则库中：仅校验了封装引脚合法性与引脚冲突，未核查外设复用规则。"
                )
                if gap_msg not in res.coverage_gaps:
                    res.coverage_gaps.append(gap_msg)

    # 2. 独立 GPIO 封装合法性与占用登记（P0-3：非法脚如 PZ99 必须 FAIL！）
    checked_gpios: list[str] = []
    for gpio in spec.get("gpios", []):
        if gpio.get("enabled", True) is False:
            continue
        pin = str(gpio.get("pin") or "").strip()
        gname = str(gpio.get("name") or pin)
        checked_gpios.append(f"{gname}({pin})")
        if pin not in valid_pins:
            res.findings.append(
                ResourceFinding(
                    code="invalid_package_pin",
                    severity="conflict",
                    resource=f"{gname}={pin}",
                    detail=f"独立 GPIO 引脚 '{pin}' 不属于 {profile['mcu']} ({profile['package']}) 可用封装引脚。",
                    evidence_ref=ref,
                )
            )
        else:
            pin_owners.setdefault(pin, []).append(
                {
                    "owner": f"GPIO {gname}",
                    "signal_id": None,
                    "time_shared_group": _norm_opt_str(gpio.get("time_shared_group")),
                    "time_shared_slot": _norm_opt_str(gpio.get("time_shared_slot")),
                }
            )

    # 仅合并同组同槽的同一外设信号。独立 GPIO 没有信号身份，显示名不参与判重。
    for pin, owners in sorted(pin_owners.items()):
        if len(owners) <= 1:
            continue
        for i in range(len(owners)):
            for j in range(i + 1, len(owners)):
                if (
                    owners[i]["signal_id"] is not None
                    and owners[i]["signal_id"] == owners[j]["signal_id"]
                    and owners[i]["time_shared_group"] == owners[j]["time_shared_group"]
                    and owners[i]["time_shared_slot"] == owners[j]["time_shared_slot"]
                ):
                    continue
                if not _is_mutually_exclusive(owners[i], owners[j]):
                    o_a, o_b = sorted((owners[i]["owner"], owners[j]["owner"]))
                    _add_unique_finding(
                        ResourceFinding(
                            code="pin_conflict",
                            severity="conflict",
                            resource=pin,
                            detail=(
                                f"引脚 {pin} 同时被 '{o_a}' 与 '{o_b}' 占用"
                                "且不存在有效的分时互斥关系。"
                            ),
                            evidence_ref=ref,
                        )
                    )

    # 3. DMA1 固定通道争用核查（仅检查 enabled=True 的请求，完整保留 time_shared_group/slot）
    dma_owners: dict[str, list[dict[str, Any]]] = {}
    for dma_req in spec.get("dma", []):
        if dma_req.get("enabled", True) is False:
            continue
        req_name = str(dma_req.get("request") or "").strip()
        channel = dma_map.get(req_name)
        if channel is None:
            res.coverage_gaps.append(f"DMA 请求 '{req_name}' 不在 {profile['mcu']} DMA1 已核验映射表中。")
            continue
        dma_owners.setdefault(channel, []).append(
            {
                "owner": req_name,
                "time_shared_group": _norm_opt_str(dma_req.get("time_shared_group")),
                "time_shared_slot": _norm_opt_str(dma_req.get("time_shared_slot")),
            }
        )

    for ch, owners in sorted(dma_owners.items()):
        if len(owners) <= 1:
            continue
        for i in range(len(owners)):
            for j in range(i + 1, len(owners)):
                if not _is_mutually_exclusive(owners[i], owners[j]):
                    d_a, d_b = sorted((owners[i]["owner"], owners[j]["owner"]))
                    _add_unique_finding(
                        ResourceFinding(
                            code="dma_channel_conflict",
                            severity="conflict",
                            resource=ch,
                            detail=(
                                f"{ch} 同时被已启用的 '{d_a}' 与 '{d_b}' 争用"
                                "（STM32F103 DMA1 为固定请求通道映射）。"
                            ),
                            evidence_ref=ref,
                        )
                    )

    # 4. EXTI 中断线同号冲突 + 封装合法性核查（完整保留 time_shared_group/slot）
    exti_owners: dict[int, list[dict[str, Any]]] = {}
    for exti in spec.get("exti", []):
        if exti.get("enabled", True) is False:
            continue
        pin = str(exti.get("pin") or "").strip()
        ename = str(exti.get("name") or pin)
        if pin not in valid_pins:
            res.findings.append(
                ResourceFinding(
                    code="invalid_package_pin",
                    severity="conflict",
                    resource=f"EXTI:{ename}={pin}",
                    detail=f"EXTI 引脚 '{pin}' 不属于 {profile['mcu']} ({profile['package']}) 可用封装引脚。",
                    evidence_ref=ref,
                )
            )
            continue
        line = _exti_line_of(pin)
        if line is None:
            res.coverage_gaps.append(f"无法解析 EXTI 引脚 '{pin}' 的中断线号。")
            continue
        exti_owners.setdefault(line, []).append(
            {
                "owner": f"{ename}({pin})",
                "pin": pin,
                "time_shared_group": _norm_opt_str(exti.get("time_shared_group")),
                "time_shared_slot": _norm_opt_str(exti.get("time_shared_slot")),
            }
        )

    for line, owners in sorted(exti_owners.items()):
        if len(owners) <= 1:
            continue
        for i in range(len(owners)):
            for j in range(i + 1, len(owners)):
                if owners[i]["pin"] != owners[j]["pin"] and not _is_mutually_exclusive(
                    owners[i], owners[j]
                ):
                    e_a, e_b = sorted((owners[i]["owner"], owners[j]["owner"]))
                    _add_unique_finding(
                        ResourceFinding(
                            code="exti_line_conflict",
                            severity="conflict",
                            resource=f"EXTI{line}",
                            detail=(
                                f"EXTI{line} 同时被 '{e_a}' 与 '{e_b}' 占用"
                                "（同号不同端口无法同时映射到同一 EXTI 线）。"
                            ),
                            evidence_ref=ref,
                        )
                    )

    # 5. BOOT0 启动配置核查（明确区分已确认安全下拉、明确悬空、显式 unknown 与未识别值）
    boot = spec.get("boot")
    boot0_raw = boot.get("boot0_state") if isinstance(boot, dict) else None
    boot0_state = str(boot0_raw).strip().lower() if boot0_raw is not None else ""
    valid_boot0_safe_states = {
        "pulled_down",
        "pulled_down_10k",
        "pulled_down_with_jumper",
        "tied_gnd",
        "gnd",
        "jumper_gnd",
        "low",
    }
    if not boot0_state:
        res.findings.append(
            ResourceFinding(
                code="missing_boot0_config",
                severity="unknown",
                resource="BOOT0",
                detail="缺少 BOOT0 启动脚上下拉或跳帽配置信息，无法确认芯片从主 Flash 稳定启动。",
                evidence_ref=ref,
            )
        )
    elif boot0_state == "floating":
        res.findings.append(
            ResourceFinding(
                code="boot0_floating",
                severity="conflict",
                resource="BOOT0",
                detail="BOOT0 处于已确认悬空状态，可能导致上电随机进入系统 Bootloader 而不执行用户固件。",
                evidence_ref=ref,
            )
        )
    elif any(tok in boot0_state for tok in _BOOT0_UNKNOWN_TOKENS):
        res.findings.append(
            ResourceFinding(
                code="unknown_boot0_config",
                severity="unknown",
                resource="BOOT0",
                detail=f"BOOT0 状态 '{boot0_raw}' 含有未确认/未知限定词，启动模式未确认（不可无条件通过）。",
                evidence_ref=ref,
            )
        )
    elif not (
        boot0_state in valid_boot0_safe_states
        or _BOOT0_SAFE_RE.match(boot0_state) is not None
    ):
        res.findings.append(
            ResourceFinding(
                code="unrecognized_boot0_state",
                severity="unknown",
                resource="BOOT0",
                detail=f"BOOT0 状态 '{boot0_raw}' 不在已知安全下拉枚举内，须人工确认主 Flash 启动条件。",
                evidence_ref=ref,
            )
        )

    res.checked_scope = {
        "verified_hardware_peripherals": sorted(set(checked_hw_periphs)),
        "unverified_empty_peripherals": sorted(set(unverified_empty_periphs)),
        "pin_only_custom_peripherals": sorted(set(pin_only_custom_periphs)),
        "checked_gpios": checked_gpios,
        "checked_dma_channels": sorted(dma_owners.keys()),
        "checked_exti_lines": [f"EXTI{k}" for k in sorted(exti_owners.keys())],
        "unchecked_aspects": [
            "电气驱动能力、PCB 走线阻抗、实时中断延迟与外接模块实际贴装状态需另行复核"
        ],
    }
    return res


def check_mcu_resources_file(path: Path) -> ResourceCheckResult:
    duplicates: set[tuple[str, int]] = set()

    def _pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        counts = Counter(key for key, _ in pairs)
        if len(counts) == len(pairs):
            return dict(pairs)
        duplicates.update((key, n) for key, n in counts.items() if n > 1)
        return _ObjectWithDuplicateKeys(pairs)

    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_pairs_hook)
    if not isinstance(data, dict):
        raise TypeError(f"{path}: 资源配置文件顶层必须为 JSON 对象")
    result = check_mcu_resources(data)
    for key, count in sorted(duplicates):
        result.findings.append(
            ResourceFinding(
                code="duplicate_json_object_key",
                severity="conflict",
                resource=key,
                detail=f"JSON 配置对象存在重复键 {key!r}（出现 {count} 次），禁止静默覆盖前值。",
                evidence_ref="schfirm.resource_allocation.v1",
            )
        )
    return result
