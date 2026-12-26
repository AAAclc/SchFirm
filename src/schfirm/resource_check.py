"""轻量级确定性 MCU 资源冲突校验器（M2 §2.1 & P0-3）.

设计边界：
1. 仅对已按官方手册核对的具体芯片封装及资源子集提供规则；
2. 未经核验的芯片绝不自动继承相似型号规则，一律返回 BLOCKED 与明确覆盖缺口；
3. 统一校验独立 GPIO、EXTI、外设引脚与软件片选的封装合法性；
4. 同一外设实例在同一启用时段内的多条拆分声明先合并再做整组复用校验，杜绝拆分绕过；
5. 对芯片明确不存在的标准外设编号（如 STM32F103C8T6 上的 USART99）报冲突，
   对库外自定义外设明确列出覆盖范围缺口，禁止无条件 PASS；
6. 精准区分真实同时冲突与合法正常场景（分时复用、未启用 DMA、软件片选、模块内部上拉未知），零误报。
"""

from __future__ import annotations

import hashlib
import itertools
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from schfirm.envelope import canonical_sha256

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
    "identity_aliases": {"STM32F103C8T6", "STM32F103C8Tx"},
    "family": "STM32F1",
    "package": "LQFP48",
    "wildcard_names": {"STM32F103C(8-B)Tx"},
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
    "debug_swd_pin_signals": {"PA13": "SYS_JTMS-SWDIO", "PA14": "SYS_JTCK-SWCLK"},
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

STM32F103CBT6_PROFILE: dict[str, Any] = {
    **STM32F103C8T6_PROFILE,
    "mcu": "STM32F103CBT6",
    "identity_aliases": {"STM32F103CBT6", "STM32F103CBTx"},
}

# DS10314 Rev 8 表 8（封装）、表 9（AF）；RM0383 Rev 4 表 27/28（DMA）。
STM32F411CEU6_PROFILE: dict[str, Any] = {
    "mcu": "STM32F411CEU6",
    "identity_aliases": {"STM32F411CEU6", "STM32F411CEUx"},
    "family": "STM32F4",
    "package": "UFQFPN48",
    "wildcard_names": {"STM32F411C(C-E)Ux"},
    "reference_manual": (
        "ST DS10314 Rev 8 Tables 2, 8–9 & RM0383 Rev 4 (§7.2.3–6 EXTI, "
        "§8.3–8.4 GPIO AF, §9.3.3 Tables 27–28 DMA)"
    ),
    "valid_gpio_pins": {
        *(f"PA{i}" for i in range(16)),
        *(f"PB{i}" for i in range(16) if i != 11),
        "PC13", "PC14", "PC15", "PH0", "PH1",
    },
    "debug_swd_pin_signals": {"PA13": "SYS_JTMS-SWDIO", "PA14": "SYS_JTCK-SWCLK"},
    "present_peripherals": {
        "USART1", "USART2", "USART6", "I2C1", "I2C2", "I2C3", "ADC1",
        *(f"SPI{i}" for i in range(1, 6)),
        *(f"TIM{i}" for i in (1, 2, 3, 4, 5, 9, 10, 11)),
    },
    "alternate_pins": {
        "USART1": {"TX": {"PA9", "PA15", "PB6"}, "RX": {"PA10", "PB3", "PB7"}},
        "USART2": {"TX": {"PA2"}, "RX": {"PA3"}},
        "USART6": {"TX": {"PA11"}, "RX": {"PA12"}},
        "I2C1": {"SCL": {"PB6", "PB8"}, "SDA": {"PB7", "PB9"}},
        "SPI1": {
            "NSS": {"PA4", "PA15"}, "SCK": {"PA5", "PB3"},
            "MISO": {"PA6", "PB4"}, "MOSI": {"PA7", "PB5"},
        },
        "TIM3": {"CH1": {"PA6", "PB4"}, "CH2": {"PA7", "PB5"}, "CH3": {"PB0"}, "CH4": {"PB1"}},
    },
    "dma_stream_requests": {
        "USART1_RX": {"DMA2_Stream2": 4, "DMA2_Stream5": 4},
        "USART1_TX": {"DMA2_Stream7": 4},
        "USART2_RX": {"DMA1_Stream5": 4, "DMA1_Stream7": 6},
        "USART2_TX": {"DMA1_Stream6": 4},
        "USART6_RX": {"DMA2_Stream1": 5, "DMA2_Stream2": 5},
        "USART6_TX": {"DMA2_Stream6": 5, "DMA2_Stream7": 5},
        "I2C1_RX": {"DMA1_Stream0": 1, "DMA1_Stream5": 1},
        "I2C1_TX": {"DMA1_Stream1": 0, "DMA1_Stream6": 1, "DMA1_Stream7": 1},
        "SPI1_RX": {"DMA2_Stream0": 3, "DMA2_Stream2": 3},
        "SPI1_TX": {"DMA2_Stream2": 2, "DMA2_Stream3": 3, "DMA2_Stream5": 3},
    },
}

VERIFIED_MCU_PROFILES: dict[str, dict[str, Any]] = {
    "STM32F103C8T6": STM32F103C8T6_PROFILE,
    "STM32F103C8Tx": STM32F103C8T6_PROFILE,
    "STM32F103CBT6": STM32F103CBT6_PROFILE,
    "STM32F103CBTx": STM32F103CBT6_PROFILE,
    "STM32F411CEU6": STM32F411CEU6_PROFILE,
    "STM32F411CEUx": STM32F411CEU6_PROFILE,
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
    mcu_identity: dict[str, Any] | None = None
    baseline_compared: bool | None = None
    upstream_hashes: dict[str, str] = field(default_factory=dict)

    @property
    def conflict_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "conflict")

    @property
    def unknown_count(self) -> int:
        return sum(1 for f in self.findings if f.severity == "unknown")

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "mcu": self.mcu,
            "verified_profile": self.verified_profile,
            "reference_manual": self.reference_manual,
            "conflict_count": self.conflict_count,
            "unknown_count": self.unknown_count,
            "findings": [f.to_dict() for f in self.findings],
            "coverage_gaps": list(self.coverage_gaps),
            "checked_scope": dict(self.checked_scope),
        }
        if self.mcu_identity is not None:
            out["mcu_identity"] = dict(self.mcu_identity)
        if self.baseline_compared is not None:
            out["baseline_compared"] = self.baseline_compared
        return out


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


def _check_dma_stream(
    res: ResourceCheckResult,
    stream_requests: dict[str, dict[str, int]],
    request: str,
    dma_req: dict[str, Any],
    reference: str,
) -> str | None:
    routes = stream_requests.get(request)
    raw_stream = _norm_opt_str(dma_req.get("instance"))
    match = re.fullmatch(r"DMA([12])_Stream([0-7])", raw_stream or "", re.IGNORECASE)
    stream = f"DMA{match[1]}_Stream{match[2]}" if match else None
    if routes is None:
        res.coverage_gaps.append(f"DMA 请求 '{request}' 不在 {res.mcu} 已核验 Stream 映射表中。")
    if raw_stream is None:
        res.coverage_gaps.append(f"DMA 请求 '{request}' 缺少物理 Stream 的 Instance，无法确认路由。")
    elif stream is None or (routes is not None and stream not in routes):
        res.findings.append(
            ResourceFinding(
                code="dma_instance_mismatch",
                severity="conflict",
                resource=f"{request}={raw_stream}",
                detail=f"DMA 请求 '{request}' 的 Stream 分配无效（已核验路由：{routes or {}}）。",
                evidence_ref=reference,
            )
        )
    elif routes is not None and dma_req.get("channel") is not None:
        channel = str(dma_req["channel"]).strip().upper().removeprefix("DMA_CHANNEL_")
        if channel != str(routes[stream]):
            res.findings.append(
                ResourceFinding(
                    code="dma_mux_channel_mismatch",
                    severity="conflict",
                    resource=f"{request}={stream}",
                    detail=(
                        f"DMA 请求 '{request}' 在 {stream} 的选择号应为 {routes[stream]}，"
                        f"实际为 '{dma_req['channel']}'。"
                    ),
                    evidence_ref=reference,
                )
            )
    return stream


def check_mcu_resources(spec: dict[str, Any]) -> ResourceCheckResult:
    """对明确的资源分配字典执行确定性冲突核查（统一封装校验 + 同实例合并校验）."""
    mcu = str(spec.get("mcu") or "").strip()
    profile = VERIFIED_MCU_PROFILES.get(mcu)
    if profile is None:
        safe_mcu = _sanitize_mcu_token(mcu) if mcu else "<missing>"
        return ResourceCheckResult(
            mcu=safe_mcu,
            verified_profile=False,
            reference_manual=None,
            coverage_gaps=[
                f"芯片 '{safe_mcu}' 未在已核验规则库中；禁止自动继承相似芯片约束，请查阅对应官方参考手册人工核对。"
            ],
        )

    res = ResourceCheckResult(
        mcu=mcu,
        verified_profile=True,
        reference_manual=profile["reference_manual"],
    )
    ref = profile["reference_manual"]
    valid_pins: set[str] = profile["valid_gpio_pins"]
    pin_groups: dict[str, list[dict[str, str]]] = profile.get("peripheral_pin_groups", {})
    alternate_pins: dict[str, dict[str, set[str]]] = profile.get("alternate_pins", {})
    present_peripherals: set[str] = profile.get("present_peripherals", set())
    dma_map: dict[str, str] = profile.get("dma1_requests", {})
    stream_requests: dict[str, dict[str, int]] = profile.get("dma_stream_requests", {})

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

            if pname in alternate_pins:
                if not merged_pins:
                    unverified_empty_periphs.append(pname)
                    gap_msg = f"外设 '{pname}' 缺少硬件引脚映射，未能核查逐脚复用。"
                    if gap_msg not in res.coverage_gaps:
                        res.coverage_gaps.append(gap_msg)
                    continue
                if has_signal_conflict:
                    continue
                pin_options = alternate_pins[pname]
                for sig, pin in merged_pins.items():
                    allowed = pin_options.get(sig)
                    if allowed is None:
                        gap_msg = f"信号 '{pname}.{sig}' 未纳入 {profile['mcu']} 已核验 AF 子集。"
                        if gap_msg not in res.coverage_gaps:
                            res.coverage_gaps.append(gap_msg)
                    elif pin in valid_pins and pin not in allowed:
                        _add_unique_finding(
                            ResourceFinding(
                                code="illegal_peripheral_pin_af",
                                severity="conflict",
                                resource=f"{pname}.{sig}",
                                detail=f"{pin} 无 {pname}.{sig} 复用，合法引脚为 {sorted(allowed)}。",
                                evidence_ref=ref,
                            )
                        )
                if merged_pins.keys() <= pin_options.keys():
                    checked_hw_periphs.append(pname)
            elif pname in pin_groups:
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
            elif _STD_PERIPH_PREFIX_RE.match(pname) and pname not in present_peripherals:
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

    # 3. F1 按固定通道、F4 按物理 Stream 核查争用，均保留分时槽。
    dma_exclusive = _same_instance_mutually_exclusive if stream_requests else _is_mutually_exclusive
    dma_owners: dict[str, list[dict[str, Any]]] = {}
    for dma_req in spec.get("dma", []):
        if dma_req.get("enabled", True) is False:
            continue
        req_name = str(dma_req.get("request") or "").strip()
        if stream_requests:
            channel = _check_dma_stream(res, stream_requests, req_name, dma_req, ref)
        else:
            channel = dma_map.get(req_name)
        if channel is None and not stream_requests:
            res.coverage_gaps.append(f"DMA 请求 '{req_name}' 不在 {profile['mcu']} DMA1 已核验映射表中。")
        if channel is None:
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
                if not dma_exclusive(owners[i], owners[j]):
                    d_a, d_b = sorted((owners[i]["owner"], owners[j]["owner"]))
                    _add_unique_finding(
                        ResourceFinding(
                            code="dma_stream_conflict" if stream_requests else "dma_channel_conflict",
                            severity="conflict",
                            resource=ch,
                            detail=(
                                f"{ch} 同时被已启用的 '{d_a}' 与 '{d_b}' 争用"
                                + ("（不同选择号也共用同一个物理 Stream）。" if stream_requests
                                   else "（STM32F103 DMA1 为固定请求通道映射）。")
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
        ("checked_dma_streams" if stream_requests else "checked_dma_channels"): sorted(dma_owners),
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
        raise TypeError("资源配置文件顶层必须为 JSON 对象")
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


# ---------------------------------------------------------------------------
# Standalone wheel-internal .ioc parser and P0-02 resource bridge
# ---------------------------------------------------------------------------

_IOC_HEX = frozenset("0123456789abcdefABCDEF")
_IOC_GPIO_BASE_RE = re.compile(r"^(P[A-Z]\d+(?:_C)?)(?:$|(?=[-\s(/\[]))")
_IOC_IP_IDX_RE = re.compile(r"^Mcu\.IP(0|[1-9]\d*)$")
_IOC_DMA_REQ_RE = re.compile(r"^Dma\.Request(0|[1-9]\d*)$")
_IOC_DMA_PARAM_RE = re.compile(r"^Dma\.([^.]+)\.(0|[1-9]\d*)\.([^.]+)$")
_IOC_SH_ITEM_RE = re.compile(r"^SH\.([^.]+)\.(0|[1-9]\d*)$")
_IOC_EXTI_SIG_RE = re.compile(r"^GPIO_EXTI(\d+)$")
_IOC_PERIPH_SIG_RE = re.compile(r"^([A-Z][A-Z0-9]*\d+)_(.+)$")
_SWD_SAFE_SIGNALS = frozenset({"SYS_JTMS-SWDIO", "SYS_JTCK-SWCLK", "SYS_SWDIO", "SYS_SWCLK"})
_SYSTEM_OSC_SIGNALS = frozenset({"RCC_OSC_IN", "RCC_OSC_OUT", "RCC_OSC32_IN", "RCC_OSC32_OUT"})


def _unescape_ioc(raw: str) -> str:
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt in ("t", "n", "r", "f"):
                out.append({"t": "\t", "n": "\n", "r": "\r", "f": "\f"}[nxt])
                i += 2
            elif nxt == "u" and i + 6 <= n and all(c in _IOC_HEX for c in raw[i + 2 : i + 6]):
                out.append(chr(int(raw[i + 2 : i + 6], 16)))
                i += 6
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _parse_ioc_entries(text: str) -> list[tuple[str, str, int]]:
    text = text.removeprefix("\ufeff")
    lines = text.splitlines()
    entries: list[tuple[str, str, int]] = []
    i = 0
    total = len(lines)
    while i < total:
        stripped = lines[i].lstrip(" \t\f")
        if not stripped or stripped[0] in ("#", "!"):
            i += 1
            continue
        start_line = i + 1
        logical = stripped
        while True:
            bs = 0
            idx = len(logical) - 1
            while idx >= 0 and logical[idx] == "\\":
                bs += 1
                idx -= 1
            if bs % 2 == 1:
                logical = logical[:-1]
                i += 1
                if i < total:
                    logical += lines[i].lstrip(" \t\f")
                else:
                    break
            else:
                break
        i += 1
        # Split on first unescaped '=' or ':'
        n = len(logical)
        j = 0
        key_tokens: list[tuple[str, bool]] = []
        sep = -1
        while j < n:
            ch = logical[j]
            if ch == "\\" and j + 1 < n:
                if (
                    logical[j + 1] == "u"
                    and j + 6 <= n
                    and all(c in _IOC_HEX for c in logical[j + 2 : j + 6])
                ):
                    key_tokens.append((logical[j : j + 6], False))
                    j += 6
                else:
                    key_tokens.append((logical[j : j + 2], False))
                    j += 2
            elif ch in ("=", ":"):
                sep = j
                break
            else:
                key_tokens.append((ch, ch in (" ", "\t", "\f")))
                j += 1
        if sep == -1:
            raise ValueError(f"第 {start_line} 行不是有效的 .ioc 键值对")
        while key_tokens and key_tokens[-1][1]:
            key_tokens.pop()
        raw_key = "".join(tok for tok, _ in key_tokens)
        if not raw_key:
            raise ValueError(f"第 {start_line} 行缺少键名")
        val_start = sep + 1
        while val_start < n and logical[val_start] in (" ", "\t", "\f"):
            val_start += 1
        entries.append((_unescape_ioc(raw_key), _unescape_ioc(logical[val_start:]), start_line))
    if not entries:
        raise ValueError(".ioc 文件不含任何有效键值对")
    return entries


def _normalize_ioc_pin(raw_pin: str) -> tuple[str, str | None]:
    if raw_pin.startswith("VP_"):
        return "virtual", None
    m = _IOC_GPIO_BASE_RE.match(raw_pin)
    if m:
        return "physical", m.group(1)
    return "physical", raw_pin.split()[0]


_QUOTED_PATH_REDACT_RE = re.compile(
    r'(?i)(["\'])(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^"\'\r\n]+|(?:\\\\|(?<!:)//)[A-Za-z0-9_.-]+[/\\][^"\'\r\n]+|/(?:Users|home|tmp|var|opt|etc|mnt|private|Volumes|root|usr|bin|sbin|srv|Applications|data|work|workspace|builds|projects|cygdrive|media|run|lib)/[^"\'\r\n]*)\1'
)
_PATH_REDACT_RE = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/]|(?:\\\\|(?<!:)//)[A-Za-z0-9_.-]+[/\\]|(?:^|(?<=[\s'\"=(,]))/(?:Users|home|tmp|var|opt|etc|mnt|private|Volumes|root|usr|bin|sbin|srv|Applications|data|work|workspace|builds|projects|cygdrive|media|run|lib)/)(?:[^\s\"'<>|,;)}\]]+(?:\s+[^\s\"'<>|,;)}\]]*[\\/][^\s\"'<>|,;)}\]]*)*)"
)


def _redact_ioc_value(val: str) -> str:
    if not val:
        return val
    import os as _os

    s = val
    for env_k in ("USERPROFILE", "HOME"):
        hv = _os.environ.get(env_k, "").strip().strip('"')
        if hv:
            for form in (hv, hv.replace("\\", "/")):
                if form and form in s:
                    s = s.replace(form, "<path>")
    s = _QUOTED_PATH_REDACT_RE.sub(r"\1<path>\1", s)
    return _PATH_REDACT_RE.sub("<path>", s)


def redact_obj_paths(obj: Any) -> Any:
    """Recursively redact host absolute paths from both keys and string values."""
    if isinstance(obj, dict):
        return {_redact_ioc_value(str(k)): redact_obj_paths(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [redact_obj_paths(v) for v in obj]
    if isinstance(obj, str):
        return _redact_ioc_value(obj)
    return obj


_SAFE_MCU_ID_RE = re.compile(r"^[A-Za-z0-9()_\-.]+$")


def _sanitize_mcu_token(val: str) -> str:
    if not val:
        return val
    redacted = _redact_ioc_value(val)
    if redacted != val:
        return "<path>"
    if not _SAFE_MCU_ID_RE.fullmatch(val):
        return "<redacted_mcu_token>"
    return val


def _resolve_ioc_identity(
    last_map: dict[str, str],
) -> tuple[dict[str, Any] | None, dict[str, Any], list[str]]:
    cpn = last_map.get("Mcu.CPN", "").strip()
    user_name = last_map.get("Mcu.UserName", "").strip()
    mcu_name = last_map.get("Mcu.Name", "").strip()
    family = last_map.get("Mcu.Family", "").strip()
    package = last_map.get("Mcu.Package", "").strip()

    safe_cpn = _sanitize_mcu_token(cpn)
    safe_user = _sanitize_mcu_token(user_name)
    safe_mcu = _sanitize_mcu_token(mcu_name)
    safe_family = _sanitize_mcu_token(family)
    safe_package = _sanitize_mcu_token(package)

    identity: dict[str, Any] = {
        "selected_field": None,
        "selected_value": None,
        "canonical_mcu": None,
        "cpn": safe_cpn or None,
        "user_name": safe_user or None,
        "mcu_name": safe_mcu or None,
        "family": safe_family or None,
        "package": safe_package or None,
    }
    gaps: list[str] = []

    selected_profile: dict[str, Any] | None = None
    for field_name, raw_val, safe_val in (
        ("Mcu.CPN", cpn, safe_cpn),
        ("Mcu.UserName", user_name, safe_user),
        ("Mcu.Name", mcu_name, safe_mcu),
    ):
        if raw_val and raw_val in VERIFIED_MCU_PROFILES:
            selected_profile = VERIFIED_MCU_PROFILES[raw_val]
            identity["selected_field"] = field_name
            identity["selected_value"] = safe_val
            break

    if selected_profile is None:
        raw_desc = safe_cpn or safe_user or safe_mcu or "<missing>"
        if mcu_name and not cpn and not user_name:
            gaps.append(
                f"仅存在通配或未登记芯片名 '{safe_mcu}'（缺少精确 Mcu.CPN / Mcu.UserName），"
                "无法确认唯一已核验型号，返回 BLOCKED。"
            )
        else:
            gaps.append(
                f"芯片 '{raw_desc}' 未在已核验规则库中；禁止自动继承相似芯片约束。"
            )
        return None, identity, gaps

    allowed_aliases: set[str] = set(selected_profile.get("identity_aliases", {selected_profile["mcu"]}))
    valid_wildcards: set[str] = set(selected_profile.get("wildcard_names", set()))

    # Cross-check EVERY non-empty identity field against selected canonical device identity (not merely shared pinout rules)
    for field_name, raw_val, safe_val in (
        ("Mcu.CPN", cpn, safe_cpn),
        ("Mcu.UserName", user_name, safe_user),
    ):
        if raw_val and raw_val not in allowed_aliases:
            gaps.append(
                f"芯片标识冲突：{identity['selected_field']}={identity['selected_value']} "
                f"({selected_profile['mcu']}) 与 {field_name}={safe_val} 不一致，拒绝自动判定。"
            )
    if mcu_name and mcu_name not in allowed_aliases and mcu_name not in valid_wildcards:
        gaps.append(
            f"芯片标识冲突：{identity['selected_field']}={identity['selected_value']} "
            f"({selected_profile['mcu']}) 与 Mcu.Name={safe_mcu} 不一致，拒绝自动判定。"
        )
    if family and family != selected_profile.get("family"):
        gaps.append(
            f"芯片系列冲突：Mcu.Family={safe_family} 与已核验规则 {selected_profile.get('family')} 不符。"
        )
    if package and package != selected_profile.get("package"):
        gaps.append(
            f"芯片封装冲突：Mcu.Package={safe_package} 与已核验规则 {selected_profile.get('package')} 不符。"
        )
    if gaps:
        return None, identity, gaps
    identity["canonical_mcu"] = selected_profile["mcu"]
    return selected_profile, identity, []


def _extract_ioc_model(
    entries: list[tuple[str, str, int]],
) -> dict[str, Any]:
    by_key_all: dict[str, list[tuple[str, int]]] = {}
    last_map: dict[str, str] = {}
    for k, v, ln in entries:
        by_key_all.setdefault(k, []).append((v, ln))
        last_map[k] = v

    declared_ips: set[str] = set()
    for k, v in last_map.items():
        if _IOC_IP_IDX_RE.fullmatch(k) and v.strip():
            declared_ips.add(v.strip())

    # SH.<sig>.<idx> -> list of resolved peripheral signal names (e.g. TIM2_CH1)
    sh_map: dict[str, list[str]] = {}
    for k, v in last_map.items():
        m = _IOC_SH_ITEM_RE.fullmatch(k)
        if m and v.strip():
            sig_token = v.split(",", 1)[0].strip()
            if sig_token:
                sh_map.setdefault(m.group(1), []).append(sig_token)

    # Collect pin signals (preserving duplicate occurrences!)
    pin_signals: list[tuple[str, str, str, int]] = []  # (raw_pin, pad, signal, line)
    virtual_pins: list[str] = []
    for k, occs in by_key_all.items():
        if not k.endswith(".Signal") or k.count(".") != 1:
            continue
        raw_pin = k.removesuffix(".Signal")
        kind, pad = _normalize_ioc_pin(raw_pin)
        if kind == "virtual" or pad is None:
            virtual_pins.append(raw_pin)
            continue
        for sig_val, ln in occs:
            sig_clean = sig_val.strip()
            if sig_clean:
                pin_signals.append((raw_pin, pad, sig_clean, ln))

    # Extract DMA requests and declared instances/selectors.
    dma_reqs: dict[int, str] = {}
    dma_instances: dict[tuple[str, int], str] = {}
    dma_channels: dict[tuple[str, int], str] = {}
    for k, v in last_map.items():
        m_req = _IOC_DMA_REQ_RE.fullmatch(k)
        if m_req and v.strip():
            dma_reqs[int(m_req.group(1))] = v.strip()
            continue
        m_p = _IOC_DMA_PARAM_RE.fullmatch(k)
        if m_p:
            request_key = (m_p.group(1), int(m_p.group(2)))
            if m_p.group(3) == "Instance" and v.strip():
                dma_instances[request_key] = v.strip()
            elif m_p.group(3) == "Channel":
                dma_channels[request_key] = v.strip()

    return {
        "by_key_all": by_key_all,
        "last_map": last_map,
        "declared_ips": declared_ips,
        "sh_map": sh_map,
        "pin_signals": pin_signals,
        "virtual_pins": sorted(set(virtual_pins)),
        "dma_reqs": dma_reqs,
        "dma_instances": dma_instances,
        "dma_channels": dma_channels,
    }


def _resolve_pin_bindings(
    model: dict[str, Any],
) -> tuple[
    list[dict[str, Any]],
    list[dict[str, Any]],
    list[dict[str, Any]],
    dict[str, list[tuple[str, str]]],
    list[str],
]:
    """Map IOC pin signals into check_mcu_resources inputs + per-pad peripheral binding index."""
    peripherals: list[dict[str, Any]] = []
    gpios: list[dict[str, Any]] = []
    extis: list[dict[str, Any]] = []
    pad_periph_bindings: dict[str, list[tuple[str, str]]] = {}
    extra_gaps: list[str] = []

    for raw_pin, pad, sig_val, _ln in model["pin_signals"]:
        if sig_val in _SWD_SAFE_SIGNALS or sig_val in _SYSTEM_OSC_SIGNALS:
            continue
        if sig_val in ("GPIO_Output", "GPIO_Input", "GPIO_Analog"):
            gpios.append({"name": f"{raw_pin}:{sig_val}", "pin": pad, "enabled": True})
            continue
        m_exti = _IOC_EXTI_SIG_RE.fullmatch(sig_val)
        if m_exti:
            extis.append({"name": raw_pin, "pin": pad, "enabled": True})
            gpios.append({"name": f"{raw_pin}:{sig_val}", "pin": pad, "enabled": True})
            continue

        resolved_targets = model["sh_map"].get(sig_val)
        candidates = resolved_targets if resolved_targets else [sig_val]
        for target in candidates:
            m_ps = _IOC_PERIPH_SIG_RE.fullmatch(target)
            if m_ps:
                inst, sig_name = m_ps.group(1), m_ps.group(2)
                # Normalize Timer ETR/CH suffix only when not resolved via SH (e.g., S_TIM2_CH1_ETR)
                peripherals.append({"instance": inst, "pins": {sig_name: pad}, "enabled": True})
                pad_periph_bindings.setdefault(pad, []).append((inst, sig_name))
            else:
                extra_gaps.append(
                    f"无法将引脚 {pad} 的信号 '{_redact_ioc_value(target)}' 映射至标准外设规则。"
                )

    return peripherals, gpios, extis, pad_periph_bindings, extra_gaps


def _check_ioc_index_consistency(last_map: dict[str, str]) -> list[tuple[str, str]]:
    """Verify Mcu.IPNb / Mcu.PinsNb / Dma.RequestsNb match contiguous 0..N-1 entries."""
    issues: list[tuple[str, str]] = []
    specs = (
        ("Mcu.IPNb", re.compile(r"^Mcu\.IP(\d+)$")),
        ("Mcu.PinsNb", re.compile(r"^Mcu\.Pin(\d+)$")),
        ("Dma.RequestsNb", re.compile(r"^Dma\.Request(\d+)$")),
    )
    for count_key, item_re in specs:
        present_idxs = sorted(int(m.group(1)) for k in last_map if (m := item_re.fullmatch(k)))
        raw_cnt = last_map.get(count_key)
        if raw_cnt is None and not present_idxs:
            continue
        if raw_cnt is None:
            issues.append((count_key, f"存在索引条目但缺失计数键 {count_key}。"))
            continue
        try:
            declared = int(raw_cnt.strip())
        except ValueError:
            issues.append((count_key, f"{count_key} 不是有效整数（{_redact_ioc_value(raw_cnt)}）。"))
            continue
        expected = list(range(declared))
        if present_idxs != expected:
            issues.append(
                (
                    count_key,
                    f"{count_key}={declared} 与实际索引列表 {present_idxs[:10]} 不一致。",
                )
            )
    return issues


def _read_ioc_text_strict(path: Path, hashes: dict[str, str], role: str) -> str:
    raw = path.read_bytes()
    hashes[role] = hashlib.sha256(raw).hexdigest()
    if b"\x00" in raw:
        raise ValueError("contains_nul_byte")
    payload = raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw
    return payload.decode("utf-8", errors="strict")


def check_mcu_resources_from_ioc(
    ioc_path: Path,
    *,
    baseline_ioc_path: Path | None = None,
) -> ResourceCheckResult:
    """P0-02：直接从 .ioc（及可选基线 .ioc）运行已核验芯片的资源冲突与用途替换检查."""
    hashes: dict[str, str] = {}
    try:
        cand_entries = _parse_ioc_entries(_read_ioc_text_strict(ioc_path, hashes, "candidate_ioc"))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return ResourceCheckResult(
            mcu="<unreadable>",
            verified_profile=False,
            reference_manual=None,
            coverage_gaps=[f"候选 .ioc 无法读取或解码（{type(exc).__name__}）。"],
            upstream_hashes=hashes,
            mcu_identity={},
            baseline_compared=False,
        )
    cand_model = _extract_ioc_model(cand_entries)
    profile, identity, id_gaps = _resolve_ioc_identity(cand_model["last_map"])

    if profile is None:
        return ResourceCheckResult(
            mcu=str(
                identity["selected_value"]
                or identity["cpn"]
                or identity["user_name"]
                or identity["mcu_name"]
                or "<missing>"
            ),
            verified_profile=False,
            reference_manual=None,
            coverage_gaps=id_gaps,
            upstream_hashes=hashes,
            mcu_identity=identity,
            baseline_compared=False,
        )

    peripherals, gpios, extis, cand_bindings, extra_gaps = _resolve_pin_bindings(cand_model)
    dma_uses_streams = bool(profile.get("dma_stream_requests"))
    if profile.get("present_peripherals"):
        bound_instances = {p["instance"] for p in peripherals}
        peripherals.extend(
            {"instance": name, "pins": {}}
            for name in sorted(cand_model["declared_ips"] - bound_instances)
            if _STD_PERIPH_PREFIX_RE.fullmatch(name)
        )
    # Stream routing in IOC uses the same verifier as structured allocations.
    dma_streams = [
        {
            "request": request,
            "instance": cand_model["dma_instances"].get((request, index)),
            "channel": cand_model["dma_channels"].get((request, index)),
        }
        for index, request in sorted(cand_model["dma_reqs"].items())
    ] if dma_uses_streams else []
    spec: dict[str, Any] = {
        "mcu": profile["mcu"],
        "peripherals": peripherals,
        "gpios": gpios,
        "exti": extis,
        "dma": dma_streams,
    }
    res = check_mcu_resources(spec)
    res.mcu_identity = identity
    res.upstream_hashes = hashes
    res.baseline_compared = False
    ref = profile["reference_manual"]

    for gap in extra_gaps:
        if gap not in res.coverage_gaps:
            res.coverage_gaps.append(gap)

    # 1. Duplicate keys & broken indices in candidate .ioc
    for key, occs in sorted(cand_model["by_key_all"].items()):
        if len(occs) > 1:
            lines_str = ",".join(str(ln) for _, ln in occs)
            res.findings.append(
                ResourceFinding(
                    code="duplicate_ioc_key",
                    severity="conflict",
                    resource=key,
                    detail=f".ioc 存在重复键 '{key}'（行 {lines_str}），禁止以后值静默覆盖前值。",
                    evidence_ref=ref,
                )
            )
    for idx_key, idx_msg in _check_ioc_index_consistency(cand_model["last_map"]):
        res.findings.append(
            ResourceFinding(
                code="ioc_index_mismatch",
                severity="conflict",
                resource=idx_key,
                detail=f"候选 .ioc 索引损坏：{idx_msg}",
                evidence_ref=ref,
            )
        )

    # 2. Exact per-pin SWD debug protection for the selected profile.
    swd_pin_signals: dict[str, str] = profile.get("debug_swd_pin_signals", {})
    cand_signals_by_pad: dict[str, list[str]] = {}
    for _raw_pin, pad, sig_val, _ln in cand_model["pin_signals"]:
        cand_signals_by_pad.setdefault(pad, []).append(sig_val)
        if profile.get("present_peripherals"):
            exti_signal = _IOC_EXTI_SIG_RE.fullmatch(sig_val)
            if exti_signal and int(exti_signal[1]) != _exti_line_of(pad):
                res.findings.append(
                    ResourceFinding(
                        code="exti_pin_line_mismatch",
                        severity="conflict",
                        resource=pad,
                        detail=f"{pad} 只能映射到 EXTI{_exti_line_of(pad)}，实际信号为 {sig_val}。",
                        evidence_ref=ref,
                    )
                )
    for swd_pin, expected_sig in sorted(swd_pin_signals.items()):
        assigned = cand_signals_by_pad.get(swd_pin, [])
        if not assigned:
            res.findings.append(
                ResourceFinding(
                    code="protected_pin_removed",
                    severity="conflict",
                    resource=swd_pin,
                    detail=(
                        f"已核验调试口引脚 {swd_pin} 缺失必需信号 {expected_sig}（被删除或未配置），"
                        "未获明确释放调试接口授权前禁止移除 SWD。"
                    ),
                    evidence_ref=ref,
                )
            )
            continue
        for sig_val in assigned:
            if sig_val != expected_sig:
                res.findings.append(
                    ResourceFinding(
                        code="protected_pin_reassigned",
                        severity="conflict",
                        resource=swd_pin,
                        detail=(
                            f"已核验调试口引脚 {swd_pin} 应保持 {expected_sig}，实际配置为 '{sig_val}'，"
                            "未获明确释放调试接口授权前禁止错配或覆盖 SWD。"
                        ),
                        evidence_ref=ref,
                    )
                )

    # 3. F1 fixed channels also check the explicit IOC Instance.
    if not dma_uses_streams:
        dma_map: dict[str, str] = profile["dma1_requests"]
        declared_ch_owners: dict[str, list[str]] = {}
        checked_dma_channels: set[str] = set()
        for idx, req_name in sorted(cand_model["dma_reqs"].items()):
            declared_inst = cand_model["dma_instances"].get((req_name, idx), "").strip()
            expected_ch = dma_map.get(req_name)
            if expected_ch is None:
                res.coverage_gaps.append(
                    f"DMA 请求 '{req_name}' 不在 {profile['mcu']} 已核验 DMA1 映射表中。"
                )
                if declared_inst:
                    declared_ch_owners.setdefault(declared_inst, []).append(req_name)
                continue
            if declared_inst:
                checked_dma_channels.add(declared_inst)
                declared_ch_owners.setdefault(declared_inst, []).append(req_name)
                if declared_inst.upper() != expected_ch.upper():
                    res.findings.append(
                        ResourceFinding(
                            code="dma_instance_mismatch",
                            severity="conflict",
                            resource=f"{req_name}={declared_inst}",
                            detail=(
                                f"DMA 请求 '{req_name}' 在 .ioc 中声明为 {declared_inst}，"
                                f"但 {profile['mcu']} 官方固定映射为 {expected_ch}。"
                            ),
                            evidence_ref=ref,
                        )
                    )
            else:
                checked_dma_channels.add(expected_ch)
                declared_ch_owners.setdefault(expected_ch, []).append(req_name)

        for ch, owners in sorted(declared_ch_owners.items()):
            if len(owners) > 1:
                unique_owners = sorted(owners)
                res.findings.append(
                    ResourceFinding(
                        code="dma_channel_conflict",
                        severity="conflict",
                        resource=ch,
                        detail=(
                            f"{ch} 同时被多个 DMA 请求争用：{', '.join(unique_owners)}。"
                        ),
                        evidence_ref=ref,
                    )
                )
        res.checked_scope["checked_dma_channels"] = sorted(checked_dma_channels)
    res.checked_scope["virtual_pins"] = cand_model["virtual_pins"]

    # 4. Baseline validation & reassignment check (required_signal_removed & same-MCU check)
    if baseline_ioc_path is not None:
        base_valid = True
        base_entries: list[tuple[str, str, int]] = []
        try:
            base_entries = _parse_ioc_entries(
                _read_ioc_text_strict(baseline_ioc_path, hashes, "baseline_ioc")
            )
        except (OSError, UnicodeDecodeError, ValueError) as exc:
            base_valid = False
            res.verified_profile = False
            res.coverage_gaps.append(
                f"基线 .ioc 无法读取或为空（{_redact_ioc_value(str(exc))}），拒绝声明已基线对照。"
            )
        if base_valid:
            base_model = _extract_ioc_model(base_entries)
            base_dups = sorted(k for k, occs in base_model["by_key_all"].items() if len(occs) > 1)
            if base_dups:
                base_valid = False
                res.verified_profile = False
                res.coverage_gaps.append(
                    f"基线 .ioc 存在重复键（{', '.join(base_dups[:5])}），无法作为可信基线进行对照。"
                )
            base_idx_issues = _check_ioc_index_consistency(base_model["last_map"])
            if base_idx_issues:
                base_valid = False
                res.verified_profile = False
                res.coverage_gaps.append(
                    f"基线 .ioc 存在索引损坏（{'; '.join(msg for _, msg in base_idx_issues[:3])}），无法作为可信基线。"
                )
            base_profile, _base_id, base_id_gaps = _resolve_ioc_identity(base_model["last_map"])
            if base_profile is None:
                base_valid = False
                res.verified_profile = False
                res.coverage_gaps.append(
                    "基线 .ioc 芯片身份未核验或存在冲突："
                    + ("；".join(base_id_gaps) if base_id_gaps else "未知原因")
                )
            elif base_profile["mcu"] != profile["mcu"]:
                base_valid = False
                res.verified_profile = False
                res.coverage_gaps.append(
                    f"基线芯片 {base_profile['mcu']} 与候选芯片 {profile['mcu']} 不一致，拒绝跨芯片基线对照。"
                )
            elif (
                not base_model["pin_signals"]
                or "Mcu.PinsNb" not in base_model["last_map"]
                or "Mcu.IPNb" not in base_model["last_map"]
            ):
                base_valid = False
                res.verified_profile = False
                res.coverage_gaps.append(
                    "基线 .ioc 缺少完整的引脚或外设声明（Mcu.PinsNb / Mcu.IPNb / *.Signal），无法作为可信基线。"
                )
            else:
                base_swd_map: dict[str, list[str]] = {}
                for _rp, bpad, bsig, _bln in base_model["pin_signals"]:
                    base_swd_map.setdefault(bpad, []).append(bsig)
                for swd_pin, exp_sig in sorted(swd_pin_signals.items()):
                    if base_swd_map.get(swd_pin) != [exp_sig]:
                        base_valid = False
                        res.verified_profile = False
                        res.coverage_gaps.append(
                            f"基线 .ioc 调试口 {swd_pin} 未声明必需信号 {exp_sig}，基线不完整。"
                        )
                        break

            if base_valid:
                res.baseline_compared = True
                _, _, _, base_bindings, _ = _resolve_pin_bindings(base_model)

                cand_periph_sigs: dict[str, set[str]] = {}
                for pairs in cand_bindings.values():
                    for inst, sig_name in pairs:
                        cand_periph_sigs.setdefault(inst, set()).add(sig_name)

                for pad, pairs in sorted(base_bindings.items()):
                    for inst, sig_name in pairs:
                        still_enabled = (
                            inst in cand_model["declared_ips"] or inst in cand_periph_sigs
                        )
                        if not still_enabled:
                            continue
                        if sig_name not in cand_periph_sigs.get(inst, set()):
                            new_sigs = [s for _, p, s, _ in cand_model["pin_signals"] if p == pad]
                            res.findings.append(
                                ResourceFinding(
                                    code="required_signal_removed",
                                    severity="conflict",
                                    resource=f"{inst}.{sig_name}({pad})",
                                    detail=(
                                        f"外设 {inst} 仍处于启用状态，但原引脚 {pad} 的必要信号 {inst}_{sig_name} "
                                        f"被移除或替换为 {new_sigs or ['<unassigned>']}，且未迁移至合法整组复用。"
                                    ),
                                    evidence_ref=ref,
                                )
                            )
    else:
        unchecked = list(res.checked_scope.get("unchecked_aspects", []))
        unchecked.append("未提供 --baseline-ioc，无法核对历史引脚用途是否被静默替换")
        res.checked_scope["unchecked_aspects"] = unchecked

    return res


def _input_binding_errors(
    structure: dict[str, Any],
    resources: dict[str, Any],
    candidate: Path | None,
    baseline: Path | None,
    require_baseline: bool,
) -> list[str]:
    """Check report integrity and both input roles, including two stale but matching reports."""
    errors: list[str] = []
    if (structure.get("tool") != "check_ioc" or structure.get("read_only") is not True
            or structure.get("schema_version") != "1.0"):
        errors.append("invalid_structure_source")
    if (resources.get("stage") != "check_resources" or resources.get("tier") != "hard_fact"
            or resources.get("schema_version") != "schfirm.v1"):
        errors.append("invalid_resource_source")
    sources = {"candidate_ioc": candidate}
    if require_baseline or baseline is not None:
        sources["baseline_ioc"] = baseline
        if not isinstance(structure.get("diff"), dict):
            errors.append("baseline_diff_missing")
    for label, report in (("structure", structure), ("resource", resources)):
        try:
            valid = report.get("artifact_sha256") == canonical_sha256(report)
        except (ValueError, TypeError, RecursionError):
            valid = False
        if not valid:
            errors.append(f"{label}_digest_invalid")
        hashes = report.get("upstream_hashes")
        if not isinstance(hashes, dict) or hashes.keys() != sources.keys():
            errors.append(f"{label}_input_roles_invalid")
    for role, path in sources.items():
        if path is None:
            errors.append(f"{role}_path_missing")
            continue
        try:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
        except (OSError, ValueError):
            errors.append(f"{role}_unreadable")
            continue
        for label, report in (("structure", structure), ("resource", resources)):
            hashes = report.get("upstream_hashes")
            if not isinstance(hashes, dict) or hashes.get(role) != digest:
                errors.append(f"{label}_{role}_mismatch")
    return errors


def evaluate_pre_generation_gate(
    ioc_rc: int,
    ioc_report: dict[str, Any] | None,
    res_rc: int,
    res_report: dict[str, Any] | None,
    *,
    require_baseline: bool = True,
    candidate_path: Path | None = None,
    baseline_path: Path | None = None,
) -> dict[str, Any]:
    """Allow only reports for the current IOC bytes. Missing live inputs fail closed."""
    reasons: list[str] = []
    decision = "ALLOW"

    if type(ioc_rc) is not int or ioc_rc != 0 or not isinstance(ioc_report, dict):
        reasons.append(f"ioc_check_failed:rc={ioc_rc}")
        decision = "FAIL"
    elif ioc_report.get("status") != "no_structural_issues":
        reasons.append(f"ioc_status_not_clean:{ioc_report.get('status')}")
        decision = "FAIL"
    elif type(ioc_report.get("exit_code")) is not int or ioc_report["exit_code"] != 0:
        reasons.append(f"ioc_exit_code_missing_or_nonzero:{ioc_report.get('exit_code')}")
        decision = "FAIL"
    else:
        ioc_issues = ioc_report.get("issues")
        if not isinstance(ioc_issues, list) or len(ioc_issues) > 0:
            reasons.append("ioc_issues_missing_or_not_empty")
            decision = "FAIL"
        ioc_diff = ioc_report.get("diff")
        if ioc_diff is not None and (not isinstance(ioc_diff, dict) or ioc_diff.get("reliable") is not True):
            reasons.append("ioc_diff_unreliable")
            decision = "FAIL"

    if not isinstance(res_report, dict):
        reasons.append("resource_report_missing")
        if decision != "FAIL":
            decision = "BLOCK"
        return {
            "allowed": False,
            "decision": decision,
            "reasons": reasons,
            "non_blocking_unknowns": [],
            "board_verified": False,
        }

    res_status = res_report.get("status")
    data = res_report.get("data")
    if type(res_rc) is not int or res_rc != 0 or res_status == "FAIL":
        reasons.append(f"resource_check_failed:rc={res_rc},status={res_status}")
        decision = "FAIL"
    elif res_status == "BLOCKED":
        reasons.append("resource_check_blocked")
        if decision != "FAIL":
            decision = "BLOCK"
    elif res_status not in ("PASS", "CONDITIONAL_PASS"):
        reasons.append(f"resource_status_invalid_or_missing:{res_status}")
        if decision != "FAIL":
            decision = "BLOCK"

    non_blocking_unknowns: list[str] = []
    if not isinstance(data, dict):
        reasons.append("resource_data_missing")
        if decision != "FAIL":
            decision = "BLOCK"
    else:
        if type(data.get("exit_code")) is not int or data["exit_code"] != res_rc:
            reasons.append("resource_exit_code_missing_or_inconsistent")
        cc = data.get("conflict_count")
        if not isinstance(cc, int) or isinstance(cc, bool):
            reasons.append("resource_conflict_count_missing_or_invalid")
            if decision != "FAIL":
                decision = "BLOCK"
        elif cc != 0:
            reasons.append(f"resource_conflicts:{cc}")
            decision = "FAIL"
        if data.get("verified_profile") is not True:
            reasons.append("mcu_profile_unverified")
            if decision != "FAIL":
                decision = "BLOCK"
        mcu_id = data.get("mcu_identity")
        if not isinstance(mcu_id, dict) or not isinstance(mcu_id.get("canonical_mcu"), str) or not mcu_id.get("canonical_mcu", "").strip():
            reasons.append("mcu_identity_missing_or_incomplete")
            if decision != "FAIL":
                decision = "BLOCK"
        if (require_baseline or baseline_path is not None) and data.get("baseline_compared") is not True:
            reasons.append("baseline_not_compared")
            if decision != "FAIL":
                decision = "BLOCK"
        gaps = data.get("coverage_gaps")
        if not isinstance(gaps, list):
            reasons.append("coverage_gaps_field_missing_or_invalid")
            if decision != "FAIL":
                decision = "BLOCK"
        elif gaps:
            reasons.append(f"coverage_gaps_present:{len(gaps)}")
            if decision != "FAIL":
                decision = "BLOCK"
        findings = data.get("findings")
        if not isinstance(findings, list):
            reasons.append("findings_field_missing_or_invalid")
            if decision != "FAIL":
                decision = "BLOCK"
        else:
            for finding in findings:
                if not isinstance(finding, dict):
                    reasons.append("invalid_finding_entry")
                    if decision != "FAIL":
                        decision = "BLOCK"
                    continue
                sev = finding.get("severity")
                code = str(finding.get("code") or "unknown")
                if sev == "conflict":
                    reasons.append(f"resource_conflict_finding:{code}")
                    decision = "FAIL"
                elif sev == "unknown":
                    if code == "missing_boot0_config":
                        non_blocking_unknowns.append(code)
                    else:
                        reasons.append(f"blocking_unknown_finding:{code}")
                        if decision != "FAIL":
                            decision = "BLOCK"
                elif sev != "advisory":
                    reasons.append(f"invalid_finding_severity:{sev}")
                    if decision != "FAIL":
                        decision = "BLOCK"

    if isinstance(ioc_report, dict):
        reasons.extend(_input_binding_errors(
            ioc_report, res_report, candidate_path, baseline_path, require_baseline
        ))
    if reasons and decision == "ALLOW":
        decision = "BLOCK"
    return {
        "allowed": decision == "ALLOW" and not reasons,
        "decision": decision,
        "reasons": reasons,
        "non_blocking_unknowns": sorted(set(non_blocking_unknowns)),
        "board_verified": False,
    }
