"""M2 §2.1 & P0-3 验收项 B 单元测试：五项反例表、同实例拆分合并、Dock V2 真实配置与未核验芯片."""

from __future__ import annotations

import json
from pathlib import Path

from schfirm.cli import main as cli_main
from schfirm.resource_check import check_mcu_resources, check_mcu_resources_file

REPO_ROOT = Path(__file__).resolve().parents[2]
DOCK_V2_RESOURCES = REPO_ROOT / "evals" / "m2" / "dock_v2_resources.json"


def _run_cli_resource_check(tmp_path: Path, capsys, spec: dict) -> tuple[int, dict]:
    p = tmp_path / "alloc.json"
    p.write_text(json.dumps(spec), encoding="utf-8")
    rc = cli_main(["check-resources", str(p)])
    return rc, json.loads(capsys.readouterr().out)


def test_p0_3_five_row_table_unit_and_cli(tmp_path: Path, capsys) -> None:
    """P0-3 必测五项表（单元测试 + schfirm check-resources CLI 双重核对）."""
    base_boot = {"boot0_state": "pulled_down_10k"}

    # Row 1: 独立 GPIO 指向 PZ99 -> FAIL，定位非法脚
    spec1 = {
        "mcu": "STM32F103C8T6",
        "gpios": [{"name": "BAD_LED", "pin": "PZ99"}],
        "boot": base_boot,
    }
    res1 = check_mcu_resources(spec1)
    assert res1.conflict_count == 1
    assert res1.findings[0].code == "invalid_package_pin"
    rc1, out1 = _run_cli_resource_check(tmp_path, capsys, spec1)
    assert rc1 == 1 and out1["status"] == "FAIL"

    # Row 2: 外设 USART99 的 TX 指向 PA1 -> FAIL（明确非法，禁止无条件 PASS）
    spec2 = {
        "mcu": "STM32F103C8T6",
        "peripherals": [{"instance": "USART99", "pins": {"TX": "PA1"}}],
        "boot": base_boot,
    }
    res2 = check_mcu_resources(spec2)
    assert res2.conflict_count == 1
    assert res2.findings[0].code == "unsupported_peripheral_on_mcu"
    rc2, out2 = _run_cli_resource_check(tmp_path, capsys, spec2)
    assert rc2 == 1 and out2["status"] == "FAIL"

    # Row 3: I2C1 同条声明 SCL=PB6、SDA=PB9 -> FAIL
    spec3 = {
        "mcu": "STM32F103C8T6",
        "peripherals": [{"instance": "I2C1", "pins": {"SCL": "PB6", "SDA": "PB9"}}],
        "boot": base_boot,
    }
    res3 = check_mcu_resources(spec3)
    assert res3.conflict_count == 1
    assert res3.findings[0].code == "illegal_peripheral_remap_group"
    rc3, out3 = _run_cli_resource_check(tmp_path, capsys, spec3)
    assert rc3 == 1 and out3["status"] == "FAIL"

    # Row 4: I2C1 分两条声明 SCL=PB6 和 SDA=PB9 -> 与合并声明给出同一冲突 FAIL
    spec4 = {
        "mcu": "STM32F103C8T6",
        "peripherals": [
            {"instance": "I2C1", "pins": {"SCL": "PB6"}},
            {"instance": "I2C1", "pins": {"SDA": "PB9"}},
        ],
        "boot": base_boot,
    }
    res4 = check_mcu_resources(spec4)
    assert res4.conflict_count == 1
    assert res4.findings[0].code == "illegal_peripheral_remap_group"
    rc4, out4 = _run_cli_resource_check(tmp_path, capsys, spec4)
    assert rc4 == 1 and out4["status"] == "FAIL"

    # Row 5: I2C1 分两条声明 SCL=PB6、SDA=PB7 -> 正常对照 PASS，交换顺序结果一致
    spec5a = {
        "mcu": "STM32F103C8T6",
        "peripherals": [
            {"instance": "I2C1", "pins": {"SCL": "PB6"}},
            {"instance": "I2C1", "pins": {"SDA": "PB7"}},
        ],
        "boot": base_boot,
    }
    spec5b = {
        "mcu": "STM32F103C8T6",
        "peripherals": [
            {"instance": "I2C1", "pins": {"SDA": "PB7"}},
            {"instance": "I2C1", "pins": {"SCL": "PB6"}},
        ],
        "boot": base_boot,
    }
    assert check_mcu_resources(spec5a).conflict_count == 0
    assert check_mcu_resources(spec5b).conflict_count == 0
    rc5a, out5a = _run_cli_resource_check(tmp_path, capsys, spec5a)
    rc5b, out5b = _run_cli_resource_check(tmp_path, capsys, spec5b)
    assert rc5a == 0 and out5a["status"] == "PASS"
    assert rc5b == 0 and out5b["status"] == "PASS"


def test_p0_3_exti_invalid_pin_and_custom_periph_coverage_gap(tmp_path: Path, capsys) -> None:
    """EXTI 非法脚必须 FAIL；未登记自定义外设必须报告 coverage_gap (CONDITIONAL_PASS) 而非无条件 PASS."""
    spec_exti = {
        "mcu": "STM32F103C8T6",
        "exti": [{"name": "BAD_IRQ", "pin": "PZ99", "enabled": True}],
        "boot": {"boot0_state": "pulled_down_10k"},
    }
    rc, out = _run_cli_resource_check(tmp_path, capsys, spec_exti)
    assert rc == 1 and out["status"] == "FAIL"

    spec_custom = {
        "mcu": "STM32F103C8T6",
        "peripherals": [{"instance": "MY_PROPRIETARY_BUS", "pins": {"DATA": "PA8"}}],
        "boot": {"boot0_state": "pulled_down_10k"},
    }
    rc_c, out_c = _run_cli_resource_check(tmp_path, capsys, spec_custom)
    assert rc_c == 0
    assert out_c["status"] == "CONDITIONAL_PASS"
    assert out_c["data"]["coverage_gaps"]


def test_case_b_preset_defects_detected_with_evidence() -> None:
    """验收项 B 缺陷样例：非法整组复用 + DMA1 同通道争用 + EXTI 同号争用 + BOOT0 缺失."""
    spec = {
        "mcu": "STM32F103C8T6",
        "peripherals": [
            {"instance": "I2C1", "pins": {"SCL": "PB6", "SDA": "PB9"}},
        ],
        "dma": [
            {"request": "SPI1_RX", "enabled": True},
            {"request": "USART3_TX", "enabled": True},
        ],
        "exti": [
            {"name": "KEY_A", "pin": "PA5", "enabled": True},
            {"name": "KEY_B", "pin": "PB5", "enabled": True},
        ],
    }
    res = check_mcu_resources(spec)
    assert res.verified_profile is True
    codes = {f.code for f in res.findings}
    assert {
        "illegal_peripheral_remap_group",
        "dma_channel_conflict",
        "exti_line_conflict",
        "missing_boot0_config",
    }.issubset(codes)
    assert res.conflict_count == 3
    assert res.unknown_count == 1


def test_case_b_normal_controls_zero_false_positives() -> None:
    """验收项 B 正常对照：分时复用、未启用 DMA、软件片选、模块内部上拉未知均不得误报硬冲突."""
    spec = {
        "mcu": "STM32F103C8T6",
        "peripherals": [
            {
                "instance": "USART1",
                "pins": {"TX": "PA9", "RX": "PA10"},
                "time_shared_group": "uart1_slot",
            },
            {
                "instance": "SPI1",
                "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"},
                "software_cs_pins": {"CS_FLASH": "PA4"},
            },
            {
                "instance": "I2C1",
                "pins": {"SCL": "PB6", "SDA": "PB7"},
                "pullup_status": "module_internal_unknown",
            },
            {"instance": "CAN1", "pins": {"RX": "PB8", "TX": "PB9"}},
            {"instance": "TIM3", "pins": {"CH3": "PB0"}},
            {
                "instance": "ALT_DIAG",
                "kind": "software",
                "pins": {"TX": "PA9"},
                "time_shared_group": "uart1_slot",
                "enabled": True,
            },
        ],
        "dma": [
            {"request": "ADC1", "enabled": True},
            {"request": "TIM2_CH3", "enabled": False},
            {"request": "SPI1_RX", "enabled": True, "time_shared_group": "dma_ch2_slot"},
            {"request": "USART3_TX", "enabled": True, "time_shared_group": "dma_ch2_slot"},
        ],
        "exti": [
            {"name": "BTN_1", "pin": "PB12", "enabled": True},
            {"name": "BTN_UNUSED", "pin": "PA12", "enabled": False},
        ],
        "boot": {"boot0_state": "pulled_down_10k"},
    }
    res = check_mcu_resources(spec)
    assert res.verified_profile is True
    assert res.conflict_count == 0
    assert res.unknown_count == 1
    assert res.findings[0].code == "unknown_module_internal_pullup"


def test_p0_3_real_dock_v2_resources_json_passes_with_explicit_scope(capsys) -> None:
    """P0-3：基于 Dock V2 真实网表与固件 BSP 的可复现资源输入核对通过并输出核对范围."""
    res = check_mcu_resources_file(DOCK_V2_RESOURCES)
    assert res.verified_profile is True
    assert res.conflict_count == 0
    assert res.unknown_count == 0
    assert set(res.checked_scope["verified_hardware_peripherals"]) == {
        "ADC1",
        "CAN1",
        "I2C1",
        "SPI1",
        "TIM3",
        "USART1",
    }
    assert res.checked_scope["unchecked_aspects"]

    rc = cli_main(["check-resources", str(DOCK_V2_RESOURCES)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "PASS"


def test_case_b_unverified_mcu_never_inherits_stm32_rules(tmp_path: Path, capsys) -> None:
    """未经核验的新芯片绝不自动继承 STM32F103 规则，返回 BLOCKED 与明确覆盖缺口."""
    spec = {
        "mcu": "CH32V203C8T6",
        "peripherals": [{"instance": "I2C1", "pins": {"SCL": "PB6", "SDA": "PB7"}}],
        "boot": {"boot0_state": "pulled_down_10k"},
    }
    rc, out = _run_cli_resource_check(tmp_path, capsys, spec)
    assert rc == 0
    assert out["status"] == "BLOCKED"
    assert out["data"]["verified_profile"] is False
    assert out["data"]["coverage_gaps"]


_VALID_F103_IOC = """\
#MicroXplorer Configuration settings - do not modify
Dma.Request0=USART3_RX
Dma.Request1=USART3_TX
Dma.RequestsNb=2
Dma.USART3_RX.0.Instance=DMA1_Channel3
Dma.USART3_TX.1.Instance=DMA1_Channel2
File.Version=6
I2C1.I2C_Mode=I2C_Fast
I2C1.IPParameters=I2C_Mode
Mcu.CPN=STM32F103C8T6
Mcu.Family=STM32F1
Mcu.IP0=DMA
Mcu.IP1=I2C1
Mcu.IP2=NVIC
Mcu.IP3=RCC
Mcu.IP4=SYS
Mcu.IP5=TIM2
Mcu.IP6=USART3
Mcu.IPNb=7
Mcu.Name=STM32F103C(8-B)Tx
Mcu.Package=LQFP48
Mcu.Pin0=PA0-WKUP
Mcu.Pin1=PA1
Mcu.Pin2=PA13
Mcu.Pin3=PA14
Mcu.Pin4=PB8
Mcu.Pin5=PB9
Mcu.Pin6=PB10
Mcu.Pin7=PB11
Mcu.Pin8=PC13-TAMPER-RTC
Mcu.Pin9=VP_SYS_VS_Systick
Mcu.PinsNb=10
Mcu.UserName=STM32F103C8Tx
PA0-WKUP.Signal=S_TIM2_CH1_ETR
PA1.Signal=S_TIM2_CH2
PA13.Signal=SYS_JTMS-SWDIO
PA14.Signal=SYS_JTCK-SWCLK
PB8.Signal=I2C1_SCL
PB9.Signal=I2C1_SDA
PB10.Signal=USART3_TX
PB11.Signal=USART3_RX
PC13-TAMPER-RTC.Signal=GPIO_Output
SH.S_TIM2_CH1_ETR.0=TIM2_CH1,Encoder_Interface
SH.S_TIM2_CH1_ETR.ConfNb=1
SH.S_TIM2_CH2.0=TIM2_CH2,Encoder_Interface
SH.S_TIM2_CH2.ConfNb=1
USART3.BaudRate=9600
USART3.IPParameters=BaudRate
VP_SYS_VS_Systick.Signal=SYS_VS_Systick
"""


def _run_cli_from_ioc(
    tmp_path: Path, capsys, ioc_text: str, *, baseline_text: str | None = None
) -> tuple[int, dict, str]:
    cand = tmp_path / "candidate.ioc"
    cand.write_text(ioc_text, encoding="utf-8")
    argv = ["check-resources", "--from-ioc", str(cand)]
    if baseline_text is not None:
        base = tmp_path / "baseline.ioc"
        base.write_text(baseline_text, encoding="utf-8")
        argv.extend(["--baseline-ioc", str(base)])
    rc = cli_main(argv)
    raw = capsys.readouterr().out
    return rc, json.loads(raw), raw


def test_ioc_identity_and_aliases(tmp_path: Path, capsys) -> None:
    """P0-02：核验 CPN/UserName/通配名/字段冲突/封装冲突/引脚别名与 SH.* 共享信号映射."""
    # 1. CPN 精确命中 + PA0-WKUP/PC13-TAMPER-RTC + SH.* TIM2 映射 -> 无冲突（仅 BOOT0 未知）
    rc, out, raw = _run_cli_from_ioc(tmp_path, capsys, _VALID_F103_IOC)
    assert rc == 0
    assert out["status"] == "CONDITIONAL_PASS"
    assert out["data"]["verified_profile"] is True
    assert out["data"]["conflict_count"] == 0
    assert out["data"]["mcu_identity"]["selected_field"] == "Mcu.CPN"
    assert "TIM2" in out["data"]["checked_scope"]["verified_hardware_peripherals"]
    assert "I2C1" in out["data"]["checked_scope"]["verified_hardware_peripherals"]
    assert "USART3" in out["data"]["checked_scope"]["verified_hardware_peripherals"]
    assert str(tmp_path) not in raw
    assert out["data"]["baseline_compared"] is False

    # 2. 缺 CPN 时回退到已登记 Mcu.UserName -> 仍精确命中
    no_cpn = _VALID_F103_IOC.replace("Mcu.CPN=STM32F103C8T6\n", "")
    rc2, out2, _ = _run_cli_from_ioc(tmp_path, capsys, no_cpn)
    assert rc2 == 0 and out2["data"]["verified_profile"] is True
    assert out2["data"]["mcu_identity"]["selected_field"] == "Mcu.UserName"

    # 3. 仅有通配名 Mcu.Name=STM32F103C(8-B)Tx -> 必须 BLOCKED
    wildcard_only = no_cpn.replace("Mcu.UserName=STM32F103C8Tx\n", "")
    rc3, out3, _ = _run_cli_from_ioc(tmp_path, capsys, wildcard_only)
    assert rc3 == 0 and out3["status"] == "BLOCKED"
    assert out3["data"]["verified_profile"] is False

    # 4. CPN 与 UserName/Family 矛盾 -> 必须 BLOCKED（不能被低优先级字段掩盖）
    conflict_id = _VALID_F103_IOC.replace("Mcu.UserName=STM32F103C8Tx", "Mcu.UserName=STM32F407VGTx")
    rc4, out4, _ = _run_cli_from_ioc(tmp_path, capsys, conflict_id)
    assert rc4 == 0 and out4["status"] == "BLOCKED"

    # 5. 封装冲突（LQFP64 != LQFP48）-> 必须 BLOCKED
    bad_pkg = _VALID_F103_IOC.replace("Mcu.Package=LQFP48", "Mcu.Package=LQFP64")
    rc5, out5, _ = _run_cli_from_ioc(tmp_path, capsys, bad_pkg)
    assert rc5 == 0 and out5["status"] == "BLOCKED"

    # 6. 未核验芯片 STM32H743VITx -> 必须 BLOCKED，绝不继承 F103 规则
    h7 = (
        "Mcu.CPN=STM32H743VIT6\nMcu.Family=STM32H7\nMcu.Package=LQFP100\n"
        "Mcu.IP0=SYS\nMcu.IPNb=1\nMcu.Pin0=PA13\nMcu.PinsNb=1\nPA13.Signal=SYS_JTMS-SWDIO\n"
    )
    rc6, out6, _ = _run_cli_from_ioc(tmp_path, capsys, h7)
    assert rc6 == 0 and out6["status"] == "BLOCKED"


def test_ioc_reassignment_and_dma_mapping(tmp_path: Path, capsys) -> None:
    """P0-02：PA13、PB8 替换与单条 DMA 错配三个单缺陷样本 + 正对照 + bad_conflicts 样本."""
    # Positive control: original vs itself -> no conflicts
    rc_ok, out_ok, _ = _run_cli_from_ioc(
        tmp_path, capsys, _VALID_F103_IOC, baseline_text=_VALID_F103_IOC
    )
    assert rc_ok == 0 and out_ok["data"]["conflict_count"] == 0
    assert out_ok["data"]["baseline_compared"] is True

    # Single defect 1: PA13 SWD reassigned to GPIO_Output -> protected_pin_reassigned
    pa13_bad = _VALID_F103_IOC.replace("PA13.Signal=SYS_JTMS-SWDIO", "PA13.Signal=GPIO_Output")
    rc1, out1, _ = _run_cli_from_ioc(tmp_path, capsys, pa13_bad, baseline_text=_VALID_F103_IOC)
    assert rc1 == 1 and out1["status"] == "FAIL"
    assert any(f["code"] == "protected_pin_reassigned" for f in out1["data"]["findings"])

    # Single defect 2: PB8 replaced from I2C1_SCL to GPIO_Output while I2C1 remains enabled
    pb8_bad = _VALID_F103_IOC.replace("PB8.Signal=I2C1_SCL", "PB8.Signal=GPIO_Output")
    rc2, out2, _ = _run_cli_from_ioc(tmp_path, capsys, pb8_bad, baseline_text=_VALID_F103_IOC)
    assert rc2 == 1 and out2["status"] == "FAIL"
    assert any(f["code"] == "required_signal_removed" for f in out2["data"]["findings"])

    # Positive control: legal full-group migration of I2C1 from PB8/PB9 to PB6/PB7, freeing PB8
    legal_mig = (
        _VALID_F103_IOC.replace("Mcu.Pin4=PB8\nMcu.Pin5=PB9\n", "Mcu.Pin4=PB6\nMcu.Pin5=PB7\n")
        .replace("Mcu.PinsNb=10", "Mcu.PinsNb=11\nMcu.Pin10=PB8")
        .replace("PB8.Signal=I2C1_SCL\nPB9.Signal=I2C1_SDA", "PB6.Signal=I2C1_SCL\nPB7.Signal=I2C1_SDA\nPB8.Signal=GPIO_Output")
    )
    rc_mig, out_mig, _ = _run_cli_from_ioc(
        tmp_path, capsys, legal_mig, baseline_text=_VALID_F103_IOC
    )
    assert rc_mig == 0 and out_mig["data"]["conflict_count"] == 0

    # Single defect 3: USART3_RX mapped to idle DMA1_Channel5 instead of DMA1_Channel3
    dma_mismatch = _VALID_F103_IOC.replace(
        "Dma.USART3_RX.0.Instance=DMA1_Channel3", "Dma.USART3_RX.0.Instance=DMA1_Channel5"
    )
    rc3, out3, _ = _run_cli_from_ioc(tmp_path, capsys, dma_mismatch, baseline_text=_VALID_F103_IOC)
    assert rc3 == 1 and out3["status"] == "FAIL"
    assert any(f["code"] == "dma_instance_mismatch" for f in out3["data"]["findings"])

    # Full conflict example: skills/schfirm/examples/f103_bad_conflicts.ioc
    bad_ex = REPO_ROOT / "skills" / "schfirm" / "examples" / "f103_bad_conflicts.ioc"
    rc_ex = cli_main(["check-resources", "--from-ioc", str(bad_ex)])
    out_ex = json.loads(capsys.readouterr().out)
    assert rc_ex == 1 and out_ex["status"] == "FAIL"
    ex_codes = {f["code"] for f in out_ex["data"]["findings"]}
    assert {
        "invalid_package_pin",
        "unsupported_peripheral_on_mcu",
        "illegal_peripheral_remap_group",
        "dma_channel_conflict",
        "protected_pin_reassigned",
    }.issubset(ex_codes)


def test_r1_p0_05_identity_baseline_swd(tmp_path: Path, capsys) -> None:
    """R1-P0-05：器件身份与可共享规则分离、基线有效性/同芯校验、逐脚 SWD 保护与原有检查不退化."""
    # 1. C8 exact CPN + C8 UserName + wildcard -> verified, keeps C8 identity
    rc_c8, out_c8, _ = _run_cli_from_ioc(tmp_path, capsys, _VALID_F103_IOC)
    assert rc_c8 == 0 and out_c8["data"]["verified_profile"] is True
    assert out_c8["data"]["mcu"] == "STM32F103C8T6"
    assert out_c8["data"]["baseline_compared"] is False

    # 2. CB exact CPN + CB UserName + wildcard -> verified, MUST preserve CB identity (not C8!)
    cb_valid = _VALID_F103_IOC.replace(
        "Mcu.CPN=STM32F103C8T6", "Mcu.CPN=STM32F103CBT6"
    ).replace("Mcu.UserName=STM32F103C8Tx", "Mcu.UserName=STM32F103CBTx")
    rc_cb, out_cb, _ = _run_cli_from_ioc(tmp_path, capsys, cb_valid)
    assert rc_cb == 0 and out_cb["data"]["verified_profile"] is True
    assert out_cb["data"]["mcu"] == "STM32F103CBT6"
    assert out_cb["data"]["mcu_identity"]["canonical_mcu"] == "STM32F103CBT6"

    # 3. Cross-mixed CB CPN + C8 UserName -> BLOCKED!
    cb_c8_mix = _VALID_F103_IOC.replace("Mcu.CPN=STM32F103C8T6", "Mcu.CPN=STM32F103CBT6")
    rc_mix1, out_mix1, _ = _run_cli_from_ioc(tmp_path, capsys, cb_c8_mix)
    assert rc_mix1 == 0 and out_mix1["status"] == "BLOCKED"
    assert out_mix1["data"]["verified_profile"] is False

    # 4. Cross-mixed C8 CPN + CB UserName -> BLOCKED!
    c8_cb_mix = _VALID_F103_IOC.replace("Mcu.UserName=STM32F103C8Tx", "Mcu.UserName=STM32F103CBTx")
    rc_mix2, out_mix2, _ = _run_cli_from_ioc(tmp_path, capsys, c8_cb_mix)
    assert rc_mix2 == 0 and out_mix2["status"] == "BLOCKED"
    assert out_mix2["data"]["verified_profile"] is False

    # 5. Wildcard only & wrong package -> BLOCKED
    wc_only = _VALID_F103_IOC.replace("Mcu.CPN=STM32F103C8T6\n", "").replace(
        "Mcu.UserName=STM32F103C8Tx\n", ""
    )
    rc_wc, out_wc, _ = _run_cli_from_ioc(tmp_path, capsys, wc_only)
    assert rc_wc == 0 and out_wc["status"] == "BLOCKED"
    bad_pkg = _VALID_F103_IOC.replace("Mcu.Package=LQFP48", "Mcu.Package=LQFP64")
    rc_pkg, out_pkg, _ = _run_cli_from_ioc(tmp_path, capsys, bad_pkg)
    assert rc_pkg == 0 and out_pkg["status"] == "BLOCKED"

    # 6. Baseline invalid / empty / duplicate key / different chip -> BLOCKED & baseline_compared=False
    _rc_empty_b, out_empty_b, _ = _run_cli_from_ioc(
        tmp_path, capsys, _VALID_F103_IOC, baseline_text=""
    )
    assert out_empty_b["status"] == "BLOCKED"
    assert out_empty_b["data"]["baseline_compared"] is False

    dup_base = _VALID_F103_IOC + "USART3.BaudRate=9600\n"
    _rc_dup_b, out_dup_b, _ = _run_cli_from_ioc(
        tmp_path, capsys, _VALID_F103_IOC, baseline_text=dup_base
    )
    assert out_dup_b["status"] == "BLOCKED"
    assert out_dup_b["data"]["baseline_compared"] is False

    h7_base = (
        "Mcu.CPN=STM32H743VIT6\nMcu.Family=STM32H7\nMcu.Package=LQFP100\n"
        "Mcu.IP0=SYS\nMcu.IPNb=1\nMcu.Pin0=PA13\nMcu.PinsNb=1\nPA13.Signal=SYS_JTMS-SWDIO\n"
    )
    _rc_h7_b, out_h7_b, _ = _run_cli_from_ioc(
        tmp_path, capsys, _VALID_F103_IOC, baseline_text=h7_base
    )
    assert out_h7_b["status"] == "BLOCKED"
    assert out_h7_b["data"]["baseline_compared"] is False

    # CB baseline vs C8 candidate -> different chip density -> BLOCKED & baseline_compared=False
    _rc_cb_b, out_cb_b, _ = _run_cli_from_ioc(
        tmp_path, capsys, _VALID_F103_IOC, baseline_text=cb_valid
    )
    assert out_cb_b["status"] == "BLOCKED"
    assert out_cb_b["data"]["baseline_compared"] is False

    # 6b. Incomplete baseline missing pin/IP declarations or SWD -> BLOCKED & baseline_compared=False (R1 Batch 2 P0-05)
    stub_base = "File.Version=6\nMcu.CPN=STM32F103C8T6\nMcu.Family=STM32F1\nMcu.Package=LQFP48\n"
    _rc_stub, out_stub, _ = _run_cli_from_ioc(tmp_path, capsys, _VALID_F103_IOC, baseline_text=stub_base)
    assert out_stub["status"] == "BLOCKED", out_stub
    assert out_stub["data"]["baseline_compared"] is False
    assert out_stub["data"]["verified_profile"] is False

    # 6c. evaluate_pre_generation_gate MUST reject missing fields (conflict_count/coverage_gaps/findings/exit_code/unreliable diff)
    from schfirm.envelope import canonical_sha256
    from schfirm.resource_check import check_mcu_resources_from_ioc, evaluate_pre_generation_gate

    rc_ok, good_res, _ = _run_cli_from_ioc(
        tmp_path, capsys, _VALID_F103_IOC, baseline_text=_VALID_F103_IOC
    )
    assert rc_ok == 0
    good_ioc = {
        "status": "no_structural_issues", "exit_code": 0, "issues": [], "diff": {"reliable": True}
    }

    def gate(ioc, resource):
        # Keep the digest valid so each assertion tests the intended missing field.
        structure = {
            "schema_version": "1.0", "tool": "check_ioc", "read_only": True,
            "upstream_hashes": good_res["upstream_hashes"], **ioc,
        }
        structure["artifact_sha256"] = canonical_sha256(structure)
        return evaluate_pre_generation_gate(
            0, structure, 0, {**resource, "artifact_sha256": canonical_sha256(resource)},
            baseline_path=tmp_path / "baseline.ioc", candidate_path=tmp_path / "candidate.ioc",
        )

    assert gate(good_ioc, good_res)["allowed"] is True
    for bad_key in ("conflict_count", "coverage_gaps", "findings", "exit_code"):
        bad_res = json.loads(json.dumps(good_res))
        del bad_res["data"][bad_key]
        g_bad = gate(good_ioc, bad_res)
        assert g_bad["allowed"] is False, f"Gate allowed missing data.{bad_key}: {g_bad}"
    bad_ioc_unrel = {"status": "no_structural_issues", "exit_code": 0, "issues": [], "diff": {"reliable": False}}
    assert gate(bad_ioc_unrel, good_res)["allowed"] is False
    bad_ioc_no_rc = {k: v for k, v in good_ioc.items() if k != "exit_code"}
    assert gate(bad_ioc_no_rc, good_res)["allowed"] is False
    bad_ioc_no_issues = {k: v for k, v in good_ioc.items() if k != "issues"}
    assert gate(bad_ioc_no_issues, good_res)["allowed"] is False
    # Tampered conflict inside findings while conflict_count=0 -> MUST FAIL!
    tampered_res = json.loads(json.dumps(good_res))
    tampered_res["data"]["findings"] = [{"code": "pin_conflict", "severity": "conflict"}]
    g_tamp = gate(good_ioc, tampered_res)
    assert g_tamp["allowed"] is False and g_tamp["decision"] == "FAIL", g_tamp
    # Missing mcu_identity -> MUST BLOCK!
    no_id_res = json.loads(json.dumps(good_res))
    del no_id_res["data"]["mcu_identity"]
    assert gate(good_ioc, no_id_res)["allowed"] is False
    # NUL byte inside candidate .ioc -> MUST BLOCK!
    nul_ioc_p = tmp_path / "nul_cand.ioc"
    nul_ioc_p.write_bytes(_VALID_F103_IOC.encode("utf-8") + b"#bad\x00\n")
    r_nul = check_mcu_resources_from_ioc(nul_ioc_p)
    assert r_nul.verified_profile is False, r_nul.to_dict()

    # 7. Structurally valid deletion of PA13 (re-indexed Mcu.Pin* and Mcu.PinsNb=9) -> FAIL citing PA13
    pa13_deleted = (
        _VALID_F103_IOC.replace("Mcu.Pin2=PA13\n", "")
        .replace("Mcu.Pin3=PA14", "Mcu.Pin2=PA14")
        .replace("Mcu.Pin4=PB8", "Mcu.Pin3=PB8")
        .replace("Mcu.Pin5=PB9", "Mcu.Pin4=PB9")
        .replace("Mcu.Pin6=PB10", "Mcu.Pin5=PB10")
        .replace("Mcu.Pin7=PB11", "Mcu.Pin6=PB11")
        .replace("Mcu.Pin8=PC13-TAMPER-RTC", "Mcu.Pin7=PC13-TAMPER-RTC")
        .replace("Mcu.Pin9=VP_SYS_VS_Systick", "Mcu.Pin8=VP_SYS_VS_Systick")
        .replace("Mcu.PinsNb=10", "Mcu.PinsNb=9")
        .replace("PA13.Signal=SYS_JTMS-SWDIO\n", "")
    )
    rc_del13, out_del13, _ = _run_cli_from_ioc(
        tmp_path, capsys, pa13_deleted, baseline_text=_VALID_F103_IOC
    )
    assert rc_del13 == 1 and out_del13["status"] == "FAIL"
    assert any(
        f["resource"] == "PA13" and f["severity"] == "conflict"
        for f in out_del13["data"]["findings"]
    )

    # 8. Both PA13 and PA14 set to SYS_JTCK-SWCLK -> FAIL citing PA13
    both_swclk = _VALID_F103_IOC.replace(
        "PA13.Signal=SYS_JTMS-SWDIO", "PA13.Signal=SYS_JTCK-SWCLK"
    )
    rc_both, out_both, _ = _run_cli_from_ioc(
        tmp_path, capsys, both_swclk, baseline_text=_VALID_F103_IOC
    )
    assert rc_both == 1 and out_both["status"] == "FAIL"
    assert any(
        f["resource"] == "PA13" and f["code"] == "protected_pin_reassigned"
        for f in out_both["data"]["findings"]
    )

    # 9. Swapped PA13/PA14 SWD signals -> FAIL citing both PA13 and PA14
    swapped_swd = _VALID_F103_IOC.replace(
        "PA13.Signal=SYS_JTMS-SWDIO\nPA14.Signal=SYS_JTCK-SWCLK",
        "PA13.Signal=SYS_JTCK-SWCLK\nPA14.Signal=SYS_JTMS-SWDIO",
    )
    rc_swp, out_swp, _ = _run_cli_from_ioc(
        tmp_path, capsys, swapped_swd, baseline_text=_VALID_F103_IOC
    )
    assert rc_swp == 1 and out_swp["status"] == "FAIL"
    swp_res = {f["resource"] for f in out_swp["data"]["findings"] if f["severity"] == "conflict"}
    assert {"PA13", "PA14"}.issubset(swp_res)

    # 10. Regression: PB8 replaced fails, legal PB8/PB9->PB6/PB7 passes, USART3_RX Ch3 passes / Ch5 fails
    pb8_bad = _VALID_F103_IOC.replace("PB8.Signal=I2C1_SCL", "PB8.Signal=GPIO_Output")
    rc_pb8, out_pb8, _ = _run_cli_from_ioc(tmp_path, capsys, pb8_bad, baseline_text=_VALID_F103_IOC)
    assert rc_pb8 == 1 and any(
        f["code"] == "required_signal_removed" for f in out_pb8["data"]["findings"]
    )
    legal_mig = (
        _VALID_F103_IOC.replace("Mcu.Pin4=PB8\nMcu.Pin5=PB9\n", "Mcu.Pin4=PB6\nMcu.Pin5=PB7\n")
        .replace("Mcu.PinsNb=10", "Mcu.PinsNb=11\nMcu.Pin10=PB8")
        .replace(
            "PB8.Signal=I2C1_SCL\nPB9.Signal=I2C1_SDA",
            "PB6.Signal=I2C1_SCL\nPB7.Signal=I2C1_SDA\nPB8.Signal=GPIO_Output",
        )
    )
    rc_mig, out_mig, _ = _run_cli_from_ioc(tmp_path, capsys, legal_mig, baseline_text=_VALID_F103_IOC)
    assert rc_mig == 0 and out_mig["data"]["conflict_count"] == 0 and out_mig["data"]["baseline_compared"] is True
    dma_bad = _VALID_F103_IOC.replace(
        "Dma.USART3_RX.0.Instance=DMA1_Channel3", "Dma.USART3_RX.0.Instance=DMA1_Channel5"
    )
    rc_dma, out_dma, _ = _run_cli_from_ioc(tmp_path, capsys, dma_bad, baseline_text=_VALID_F103_IOC)
    assert rc_dma == 1 and any(
        f["code"] == "dma_instance_mismatch" for f in out_dma["data"]["findings"]
    )



def test_audit_f4_time_sharing_bypass_unknown_signal_boot0_and_empty_pins(
    tmp_path: Path, capsys
) -> None:
    """独立复核 F4：常驻+分组、不同分组绕过、USART1.NSS 未知信号、boot0_state=unknown 与空 pins 声明."""
    base_boot = {"boot0_state": "pulled_down_10k"}

    # 1. 常驻 I2C1.SCL=PB6 + 分组 a 的 I2C1.SCL=PB8（含反转顺序）-> 必 FAIL
    p_a = {"instance": "I2C1", "pins": {"SCL": "PB6"}}
    p_b = {"instance": "I2C1", "pins": {"SCL": "PB8"}, "time_shared_group": "a"}
    for order in ([p_a, p_b], [p_b, p_a]):
        res = check_mcu_resources({"mcu": "STM32F103C8T6", "peripherals": order, "boot": base_boot})
        assert res.conflict_count >= 1
        assert any(f.code == "duplicate_peripheral_signal_conflict" for f in res.findings)

    # 2. 不同分组 a (SCL=PB6) 与 b (SDA=PB9) 无互斥证据（含反转顺序）-> 必 FAIL
    g_a = {"instance": "I2C1", "pins": {"SCL": "PB6"}, "time_shared_group": "a"}
    g_b = {"instance": "I2C1", "pins": {"SDA": "PB9"}, "time_shared_group": "b"}
    for order in ([g_a, g_b], [g_b, g_a]):
        res = check_mcu_resources({"mcu": "STM32F103C8T6", "peripherals": order, "boot": base_boot})
        assert res.conflict_count >= 1
        assert any(f.code == "illegal_peripheral_remap_group" for f in res.findings)

    # 3. 合法显式同组分时不同 slot 的两种 I2C1 完整复用 -> PASS
    res_slot = check_mcu_resources(
        {
            "mcu": "STM32F103C8T6",
            "peripherals": [
                {
                    "instance": "I2C1",
                    "pins": {"SCL": "PB6", "SDA": "PB7"},
                    "time_shared_group": "i2c_mux",
                    "time_shared_slot": "bus_a",
                },
                {
                    "instance": "I2C1",
                    "pins": {"SCL": "PB8", "SDA": "PB9"},
                    "time_shared_group": "i2c_mux",
                    "time_shared_slot": "bus_b",
                },
            ],
            "boot": base_boot,
        }
    )
    assert res_slot.conflict_count == 0

    # 4. USART1.TX=PA9 + 非法信号 NSS=PA1 -> FAIL；SPI1 硬件 NSS=PA4 -> PASS
    res_nss_bad = check_mcu_resources(
        {
            "mcu": "STM32F103C8T6",
            "peripherals": [{"instance": "USART1", "pins": {"TX": "PA9", "NSS": "PA1"}}],
            "boot": base_boot,
        }
    )
    assert res_nss_bad.conflict_count == 1
    assert res_nss_bad.findings[0].code == "unsupported_signal_on_peripheral"

    res_spi_nss = check_mcu_resources(
        {
            "mcu": "STM32F103C8T6",
            "peripherals": [
                {"instance": "SPI1", "pins": {"NSS": "PA4", "SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"}}
            ],
            "boot": base_boot,
        }
    )
    assert res_spi_nss.conflict_count == 0

    # 5. boot0_state="unknown" -> unknown_count==1 且 CLI 为 CONDITIONAL_PASS
    rc_boot, out_boot = _run_cli_resource_check(
        tmp_path,
        capsys,
        {"mcu": "STM32F103C8T6", "boot": {"boot0_state": "unknown"}},
    )
    assert rc_boot == 0
    assert out_boot["status"] == "CONDITIONAL_PASS"
    assert out_boot["data"]["unknown_count"] == 1

    # 6. USART1 缺 pins（pins={}）不得列为已核验外设，必须报 coverage_gap -> CONDITIONAL_PASS
    rc_empty, out_empty = _run_cli_resource_check(
        tmp_path,
        capsys,
        {
            "mcu": "STM32F103C8T6",
            "peripherals": [{"instance": "USART1", "pins": {}}],
            "boot": base_boot,
        },
    )
    assert rc_empty == 0
    assert out_empty["status"] == "CONDITIONAL_PASS"
    assert "USART1" not in out_empty["data"]["checked_scope"]["verified_hardware_peripherals"]
    assert "USART1" in out_empty["data"]["checked_scope"]["unverified_empty_peripherals"]
    assert out_empty["data"]["coverage_gaps"]


def test_audit_r2_item_b1_same_group_same_slot_conflicts_for_gpio_dma_exti_and_mixed() -> None:
    """第二轮复核项 B1：GPIO、DMA、EXTI 及 GPIO+外设混合在同组同槽必须 FAIL，异槽允许 PASS."""
    boot = {"boot0_state": "pulled_down_10k"}

    # 1. GPIO 两功能共用 PA0
    for slots, exp_conflicts in (((None, None), 1), (("a", "a"), 1), (("a", "b"), 0)):
        g1 = {"name": "SIG_A", "pin": "PA0"}
        g2 = {"name": "SIG_B", "pin": "PA0"}
        if slots[0] is not None:
            g1.update({"time_shared_group": "G", "time_shared_slot": slots[0]})
            g2.update({"time_shared_group": "G", "time_shared_slot": slots[1]})
        res = check_mcu_resources({"mcu": "STM32F103C8T6", "gpios": [g1, g2], "boot": boot})
        assert res.conflict_count == exp_conflicts

    # 2. SPI1_RX 与 USART3_TX 争用 DMA1_Channel2
    for slots, exp_conflicts in (((None, None), 1), (("a", "a"), 1), (("a", "b"), 0)):
        d1 = {"request": "SPI1_RX", "enabled": True}
        d2 = {"request": "USART3_TX", "enabled": True}
        if slots[0] is not None:
            d1.update({"time_shared_group": "G", "time_shared_slot": slots[0]})
            d2.update({"time_shared_group": "G", "time_shared_slot": slots[1]})
        res = check_mcu_resources({"mcu": "STM32F103C8T6", "dma": [d1, d2], "boot": boot})
        assert res.conflict_count == exp_conflicts

    # 3. PA0 与 PB0 争用 EXTI0
    for slots, exp_conflicts in (((None, None), 1), (("a", "a"), 1), (("a", "b"), 0)):
        e1 = {"name": "IRQ_A", "pin": "PA0", "enabled": True}
        e2 = {"name": "IRQ_B", "pin": "PB0", "enabled": True}
        if slots[0] is not None:
            e1.update({"time_shared_group": "G", "time_shared_slot": slots[0]})
            e2.update({"time_shared_group": "G", "time_shared_slot": slots[1]})
        res = check_mcu_resources({"mcu": "STM32F103C8T6", "exti": [e1, e2], "boot": boot})
        assert res.conflict_count == exp_conflicts

    # 4. GPIO 与外设混合占用 PA9
    for slots, exp_conflicts in ((("a", "a"), 1), (("a", "b"), 0)):
        res = check_mcu_resources(
            {
                "mcu": "STM32F103C8T6",
                "peripherals": [
                    {
                        "instance": "USART1",
                        "pins": {"TX": "PA9"},
                        "time_shared_group": "G",
                        "time_shared_slot": slots[0],
                    }
                ],
                "gpios": [
                    {
                        "name": "LED_TX",
                        "pin": "PA9",
                        "time_shared_group": "G",
                        "time_shared_slot": slots[1],
                    }
                ],
                "boot": boot,
            }
        )
        assert res.conflict_count == exp_conflicts


def test_audit_r2_item_b2_software_cs_key_collision_does_not_hide_pin_conflict() -> None:
    """第二轮复核项 B2：software_cs_pins 键名与硬件信号同名(如 SCK)不得覆盖掩盖 PA5 引脚冲突."""
    spec = {
        "mcu": "STM32F103C8T6",
        "peripherals": [
            {
                "instance": "SPI1",
                "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"},
                "software_cs_pins": {"SCK": "PA4"},
            }
        ],
        "gpios": [{"name": "LED_CLASH", "pin": "PA5"}],
        "boot": {"boot0_state": "pulled_down_10k"},
    }
    res = check_mcu_resources(spec)
    codes = {f.code for f in res.findings}
    assert "software_cs_signal_name_collision" in codes
    assert "pin_conflict" in codes
    assert res.conflict_count >= 2


def test_audit_r2_boot0_strict_whitelist_and_duplicate_decl_linear_scaling(
    tmp_path: Path, capsys
) -> None:
    """第二轮复核：含未知限定词的 BOOT0 字符串不得无条件 PASS；50 条重复声明线性耗时完成."""
    import time

    for ambiguous_boot in ("pulled_down_unknown", "gnd_unverified", "pulled_down_maybe"):
        rc, out = _run_cli_resource_check(
            tmp_path, capsys, {"mcu": "STM32F103C8T6", "boot": {"boot0_state": ambiguous_boot}}
        )
        assert rc == 0
        assert out["status"] == "CONDITIONAL_PASS"
        assert out["data"]["unknown_count"] == 1

    for safe_boot in ("pulled_down_10k", "pulled_down_4k7", "gnd_direct"):
        res_ok = check_mcu_resources({"mcu": "STM32F103C8T6", "boot": {"boot0_state": safe_boot}})
        assert res_ok.unknown_count == 0 and res_ok.conflict_count == 0

    many_dups = {
        "mcu": "STM32F103C8T6",
        "peripherals": [{"instance": "I2C1", "pins": {"SCL": "PB6", "SDA": "PB7"}} for _ in range(50)],
        "boot": {"boot0_state": "pulled_down_10k"},
    }
    t0 = time.perf_counter()
    res_many = check_mcu_resources(many_dups)
    elapsed = time.perf_counter() - t0
    assert res_many.conflict_count == 0
    assert elapsed < 0.25


def test_audit_r3_p0_3a_resource_key_order_and_json_duplicate_key_invariance(
    tmp_path: Path, capsys
) -> None:
    """第三轮复核 P0-3a：pins 与 software_cs_pins 含尾空格同名键或原始 JSON 重复键时，交换顺序必须给出完全一致的 FAIL 结论."""
    # 1. 硬件 pins 尾空格冲突：trim-hw-0 vs trim-hw-1
    trim_hw_0 = tmp_path / "trim-hw-0.json"
    trim_hw_1 = tmp_path / "trim-hw-1.json"
    trim_hw_0.write_text(
        '{"mcu": "STM32F103C8T6", "boot": {"boot0_state": "pulled_down_10k"}, '
        '"peripherals": [{"instance": "SPI1", "pins": {"SCK ": "PB3", "SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"}}], '
        '"gpios": [{"name": "LED", "pin": "PB3"}]}',
        encoding="utf-8",
    )
    trim_hw_1.write_text(
        '{"mcu": "STM32F103C8T6", "boot": {"boot0_state": "pulled_down_10k"}, '
        '"peripherals": [{"instance": "SPI1", "pins": {"MOSI": "PA7", "MISO": "PA6", "SCK": "PA5", "SCK ": "PB3"}}], '
        '"gpios": [{"name": "LED", "pin": "PB3"}]}',
        encoding="utf-8",
    )
    assert cli_main(["check-resources", str(trim_hw_0)]) == 1
    out_hw_0 = json.loads(capsys.readouterr().out)
    assert cli_main(["check-resources", str(trim_hw_1)]) == 1
    out_hw_1 = json.loads(capsys.readouterr().out)
    assert out_hw_0["status"] == "FAIL" and out_hw_1["status"] == "FAIL"
    assert out_hw_0["data"]["findings"] == out_hw_1["data"]["findings"]
    hw_codes = {f["code"] for f in out_hw_0["data"]["findings"]}
    assert {"ambiguous_signal_key_after_normalization", "duplicate_peripheral_signal_conflict", "pin_conflict"} <= hw_codes
    assert any(f["code"] == "pin_conflict" and f["resource"] == "PB3" for f in out_hw_0["data"]["findings"])

    # 2. 软件片选尾空格冲突：trim-cs-0 vs trim-cs-1
    trim_cs_0 = tmp_path / "trim-cs-0.json"
    trim_cs_1 = tmp_path / "trim-cs-1.json"
    trim_cs_0.write_text(
        '{"mcu": "STM32F103C8T6", "boot": {"boot0_state": "pulled_down_10k"}, '
        '"peripherals": [{"instance": "SPI1", "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"}, '
        '"software_cs_pins": {"CS ": "PA0", "CS": "PA4"}}], '
        '"gpios": [{"name": "LED", "pin": "PA0"}]}',
        encoding="utf-8",
    )
    trim_cs_1.write_text(
        '{"mcu": "STM32F103C8T6", "boot": {"boot0_state": "pulled_down_10k"}, '
        '"peripherals": [{"instance": "SPI1", "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"}, '
        '"software_cs_pins": {"CS": "PA4", "CS ": "PA0"}}], '
        '"gpios": [{"name": "LED", "pin": "PA0"}]}',
        encoding="utf-8",
    )
    assert cli_main(["check-resources", str(trim_cs_0)]) == 1
    out_cs_0 = json.loads(capsys.readouterr().out)
    assert cli_main(["check-resources", str(trim_cs_1)]) == 1
    out_cs_1 = json.loads(capsys.readouterr().out)
    assert out_cs_0["status"] == "FAIL" and out_cs_1["status"] == "FAIL"
    assert out_cs_0["data"]["findings"] == out_cs_1["data"]["findings"]
    cs_codes = {f["code"] for f in out_cs_0["data"]["findings"]}
    assert {"ambiguous_signal_key_after_normalization", "duplicate_software_cs_signal_conflict", "pin_conflict"} <= cs_codes
    assert any(f["code"] == "pin_conflict" and f["resource"] == "PA0" for f in out_cs_0["data"]["findings"])

    # 3. 原始 JSON 对象字面重复键同样保留物理占用并报冲突
    dup_json_0 = tmp_path / "dup-raw-0.json"
    dup_json_1 = tmp_path / "dup-raw-1.json"
    dup_json_0.write_text(
        '{"mcu": "STM32F103C8T6", "boot": {"boot0_state": "pulled_down_10k"}, '
        '"peripherals": [{"instance": "SPI1", "pins": {"SCK": "PB3", "SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"}}], '
        '"gpios": [{"name": "LED", "pin": "PB3"}]}',
        encoding="utf-8",
    )
    dup_json_1.write_text(
        '{"mcu": "STM32F103C8T6", "boot": {"boot0_state": "pulled_down_10k"}, '
        '"peripherals": [{"instance": "SPI1", "pins": {"SCK": "PA5", "SCK": "PB3", "MISO": "PA6", "MOSI": "PA7"}}], '
        '"gpios": [{"name": "LED", "pin": "PB3"}]}',
        encoding="utf-8",
    )
    assert cli_main(["check-resources", str(dup_json_0)]) == 1
    d0 = json.loads(capsys.readouterr().out)
    assert cli_main(["check-resources", str(dup_json_1)]) == 1
    d1 = json.loads(capsys.readouterr().out)
    assert d0["status"] == "FAIL" and d1["status"] == "FAIL"
    assert any(f["code"] == "pin_conflict" and f["resource"] == "PB3" for f in d0["data"]["findings"])
    assert any(f["code"] == "pin_conflict" and f["resource"] == "PB3" for f in d1["data"]["findings"])


def test_audit_r3_p0_3b_split_declarations_software_cs_collision_and_mutex_control() -> None:
    """第三轮复核 P0-3b：拆分声明不得绕过软硬件信号同名碰撞或软件片选冲突，改名与真分时互斥对照保持 PASS."""
    whole_collision = {
        "mcu": "STM32F103C8T6",
        "boot": {"boot0_state": "pulled_down_10k"},
        "peripherals": [
            {
                "instance": "SPI1",
                "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"},
                "software_cs_pins": {"SCK": "PA4"},
            }
        ],
    }
    split_collision_fwd = {
        "mcu": "STM32F103C8T6",
        "boot": {"boot0_state": "pulled_down_10k"},
        "peripherals": [
            {"instance": "SPI1", "pins": {"SCK": "PA5", "MISO": "PA6"}},
            {"instance": "SPI1", "pins": {"MOSI": "PA7"}, "software_cs_pins": {"SCK": "PA4"}},
        ],
    }
    split_collision_rev = {
        "mcu": "STM32F103C8T6",
        "boot": {"boot0_state": "pulled_down_10k"},
        "peripherals": list(reversed(split_collision_fwd["peripherals"])),
    }

    r_whole = check_mcu_resources(whole_collision)
    r_split_f = check_mcu_resources(split_collision_fwd)
    r_split_r = check_mcu_resources(split_collision_rev)
    for r in (r_whole, r_split_f, r_split_r):
        assert r.conflict_count >= 1
        assert any(
            f.code == "software_cs_signal_name_collision" and f.resource == "SPI1.SCK"
            for f in r.findings
        )
    assert [f.to_dict() for f in r_whole.findings] == [f.to_dict() for f in r_split_f.findings]
    assert [f.to_dict() for f in r_split_f.findings] == [f.to_dict() for f in r_split_r.findings]

    # 改名为 CS_FLASH 的合法拆分与整条对照均 PASS
    for valid_cs in (
        {
            "mcu": "STM32F103C8T6",
            "boot": {"boot0_state": "pulled_down_10k"},
            "peripherals": [
                {
                    "instance": "SPI1",
                    "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"},
                    "software_cs_pins": {"CS_FLASH": "PA4"},
                }
            ],
        },
        {
            "mcu": "STM32F103C8T6",
            "boot": {"boot0_state": "pulled_down_10k"},
            "peripherals": [
                {"instance": "SPI1", "pins": {"SCK": "PA5", "MISO": "PA6"}},
                {"instance": "SPI1", "pins": {"MOSI": "PA7"}, "software_cs_pins": {"CS_FLASH": "PA4"}},
            ],
        },
    ):
        rv = check_mcu_resources(valid_cs)
        assert rv.conflict_count == 0
        assert rv.unknown_count == 0

    # 明确互斥的不同时间槽合法分时复用保持 PASS
    valid_mutex_slots = {
        "mcu": "STM32F103C8T6",
        "boot": {"boot0_state": "pulled_down_10k"},
        "peripherals": [
            {
                "instance": "SPI1",
                "time_shared_group": "bus_mux",
                "time_shared_slot": "slot_flash",
                "pins": {"SCK": "PA5", "MISO": "PA6", "MOSI": "PA7"},
                "software_cs_pins": {"CS_DEV": "PA4"},
            },
            {
                "instance": "SPI1",
                "time_shared_group": "bus_mux",
                "time_shared_slot": "slot_alt",
                "pins": {"SCK": "PB3", "MISO": "PB4", "MOSI": "PB5"},
                "software_cs_pins": {"CS_DEV": "PA0"},
            },
        ],
    }
    rm = check_mcu_resources(valid_mutex_slots)
    assert rm.conflict_count == 0
    assert rm.unknown_count == 0


def test_audit_r3_p2_mixed_groups_coactive_enumeration_linear_time() -> None:
    """第三轮复核 P2：1 组双互斥槽叠加 25 个不同单槽分组时仅构造 2 个极大有效集，无指数退化."""
    import time

    from schfirm.resource_check import _maximal_coactive_groups

    periphs = [
        {
            "instance": "I2C1",
            "time_shared_group": "g_mutex",
            "time_shared_slot": "slot_a",
            "pins": {"SCL": "PB6", "SDA": "PB7"},
        },
        {
            "instance": "I2C1",
            "time_shared_group": "g_mutex",
            "time_shared_slot": "slot_b",
            "pins": {"SCL": "PB8", "SDA": "PB9"},
        },
        *[
            {
                "instance": "I2C1",
                "time_shared_group": f"g_other_{idx}",
                "time_shared_slot": "only_slot",
                "pins": {"SCL": "PB6"},
            }
            for idx in range(25)
        ],
    ]
    t0 = time.perf_counter()
    groups = _maximal_coactive_groups(periphs)
    res = check_mcu_resources(
        {
            "mcu": "STM32F103C8T6",
            "boot": {"boot0_state": "pulled_down_10k"},
            "peripherals": periphs,
        }
    )
    elapsed = time.perf_counter() - t0
    assert len(groups) == 2
    assert res.conflict_count >= 1  # slot_b PB8/PB9 与常驻单槽组 PB6 必检出 SCL 冲突
    assert elapsed < 0.05


def test_audit_r4_gpio_name_cannot_hide_peripheral_occupancy(tmp_path: Path, capsys) -> None:
    """GPIO 与硬件信号或软件片选同名时仍是独立占用，只有异槽或禁用才释放。"""
    spi = {
        "instance": "SPI1",
        "pins": {"SCK": "PA5"},
        "software_cs_pins": {"FLASH": "PA4"},
    }
    base = {"mcu": "STM32F103C8T6", "boot": {"boot0_state": "gnd_direct"}}
    for name, pin in (("SPI1.SCK", "PA5"), ("SPI1.SW_CS.FLASH", "PA4")):
        slot = {"time_shared_group": "G", "time_shared_slot": "A"}
        for timing in ({}, slot):
            spec = {
                **base,
                "peripherals": [{**spi, **timing}],
                "gpios": [{"name": name, "pin": pin, **timing}],
            }
            rc, out = _run_cli_resource_check(tmp_path, capsys, spec)
            assert (rc, out["status"]) == (1, "FAIL")
            assert [(f["code"], f["resource"]) for f in out["data"]["findings"]] == [
                ("pin_conflict", pin)
            ]
        for other in ({"time_shared_slot": "B"}, {"enabled": False}):
            gpio = {"name": name, "pin": pin, **slot, **other}
            spec = {**base, "peripherals": [{**spi, **slot}], "gpios": [gpio]}
            assert check_mcu_resources(spec).conflict_count == 0
    assert check_mcu_resources({**base, "peripherals": [spi, spi]}).conflict_count == 0


def test_audit_r4_pin_mappings_reject_arrays_before_dict_conversion(tmp_path: Path, capsys) -> None:
    pairs = [["SCK", "PB3"], ["SCK", "PA5"]]
    for field in ("pins", "software_cs_pins"):
        for value in (pairs, pairs[::-1], [], None):
            spi = {"instance": "SPI1", "pins": {"MOSI": "PA7"}, field: value}
            spec = {
                "mcu": "STM32F103C8T6",
                "boot": {"boot0_state": "gnd_direct"},
                "peripherals": [spi],
            }
            rc, out = _run_cli_resource_check(tmp_path, capsys, spec)
            assert (rc, out["status"]) == (1, "FAIL")
            assert any(
                f["code"] == "invalid_signal_pin_mapping" and f["resource"] == f"SPI1.{field}"
                for f in out["data"]["findings"]
            )


def test_audit_r4_raw_duplicates_do_not_overwrite_real_whitespace_keys(tmp_path: Path, capsys) -> None:
    """原始重复键不能占用真实的尾空格键，且所有物理占用都要保留。"""
    for field in ("pins", "software_cs_pins"):
        outcomes = []
        for entries in (
            '"SCK":"PA5","SCK":"PB3","SCK ":"PA5"',
            '"SCK ":"PA5","SCK":"PA5","SCK":"PB3"',
        ):
            path = tmp_path / f"raw-{len(outcomes)}.json"
            path.write_text(
                '{"mcu":"STM32F103C8T6","boot":{"boot0_state":"gnd_direct"},'
                '"gpios":[{"name":"LED","pin":"PB3"}],'
                '"peripherals":[{"instance":"SPI1","' + field + '":{' + entries + '}}]}',
                encoding="utf-8",
            )
            assert cli_main(["check-resources", str(path)]) == 1
            findings = json.loads(capsys.readouterr().out)["data"]["findings"]
            assert any(f["code"] == "duplicate_json_object_key" for f in findings)
            assert any(f["code"] == "pin_conflict" and f["resource"] == "PB3" for f in findings)
            outcomes.append(findings)
        assert outcomes[0] == outcomes[1]
