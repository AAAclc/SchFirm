from pathlib import Path

import pytest

from schfirm.envelope import build_envelope, canonical_sha256
from schfirm.resource_check import (
    check_mcu_resources,
    check_mcu_resources_from_ioc,
    evaluate_pre_generation_gate,
)


def check(**spec):
    return check_mcu_resources({"mcu": "STM32F411CEU6", "boot": {"boot0_state": "low"}, **spec})


def codes(result):
    return {finding.code for finding in result.findings if finding.severity == "conflict"}


def test_f411_independent_pin_mux_and_f103_remap():
    peripherals = [
        {"instance": "I2C1", "pins": {"SCL": "PB6"}},
        {"instance": "I2C1", "pins": {"SDA": "PB9"}},
        {"instance": "USART1", "pins": {"TX": "PA9", "RX": "PB7"}},
    ]
    result = check(peripherals=peripherals)
    assert result.verified_profile
    assert not result.coverage_gaps
    assert not codes(result)
    assert result.checked_scope["verified_hardware_peripherals"] == ["I2C1", "USART1"]
    assert "illegal_peripheral_remap_group" in codes(check(mcu="STM32F103C8T6", peripherals=peripherals))


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ({"gpios": [{"pin": "PB11"}]}, "invalid_package_pin"),
        ({"gpios": [{"pin": "PC6"}]}, "invalid_package_pin"),
        ({"peripherals": [{"instance": "USART2", "pins": {"TX": "PA9"}}]}, "illegal_peripheral_pin_af"),
        ({"peripherals": [{"instance": "USART3", "pins": {"RX": "PB10"}}]}, "unsupported_peripheral_on_mcu"),
        ({"exti": [{"pin": "PA5"}, {"pin": "PB5"}]}, "exti_line_conflict"),
    ],
)
def test_f411_known_conflicts(spec, expected):
    assert codes(check(**spec)) == {expected}


def test_f411_only_verified_signals_pass():
    result = check(peripherals=[{"instance": "USART1", "pins": {"CTS": "PA11"}}])
    assert not codes(result)
    assert any("USART1.CTS" in gap for gap in result.coverage_gaps)
    result = check(peripherals=[{"instance": "SPI2", "pins": {"SCK": "PB13"}}])
    assert not codes(result)
    assert any("SPI2" in gap for gap in result.coverage_gaps)


def test_f411_dma_uses_stream_plus_selector():
    result = check(dma=[
        {"request": "USART2_RX", "instance": "DMA1_Stream7", "channel": "DMA_CHANNEL_6"},
        {"request": "I2C1_TX", "instance": "DMA1_Stream6", "channel": 1},
        {"request": "USART1_TX", "instance": "DMA2_Stream7"},
    ])
    assert not codes(result)
    assert not result.coverage_gaps
    assert result.checked_scope["checked_dma_streams"] == ["DMA1_Stream6", "DMA1_Stream7", "DMA2_Stream7"]


@pytest.mark.parametrize(
    ("instance", "channel", "expected"),
    [
        ("DMA2_Stream5", 4, "dma_instance_mismatch"),
        ("DMA1_Stream7", 4, "dma_mux_channel_mismatch"),
        ("DMA1_Channel6", None, "dma_instance_mismatch"),
        ("DMA1_Stream7", "", "dma_mux_channel_mismatch"),
    ],
)
def test_f411_wrong_dma_tuple(instance, channel, expected):
    result = check(dma=[{"request": "USART2_RX", "instance": instance, "channel": channel}])
    assert codes(result) == {expected}


def test_f411_same_stream_contends_even_with_distinct_mux_channels():
    a = {"request": "SPI1_TX", "instance": "DMA2_Stream5", "channel": 3, "time_shared_group": "io"}
    b = {"request": "USART1_RX", "instance": "DMA2_Stream5", "channel": 4, "time_shared_group": "io"}
    assert codes(check(dma=[a, b])) == {"dma_stream_conflict"}
    assert codes(check(dma=[dict(a, time_shared_slot="a"), dict(b, time_shared_slot="a")])) == {
        "dma_stream_conflict"
    }
    assert not codes(check(dma=[dict(a, time_shared_slot="a"), dict(b, time_shared_slot="b")]))
    assert not codes(check(dma=[a, dict(b, enabled=False)]))
    assert check(dma=[{"request": "USART1_RX"}]).coverage_gaps
    assert check(dma=[{"request": "TIM2_UP", "instance": "DMA1_Stream1"}]).coverage_gaps


IOC = """Mcu.CPN=STM32F411CEU6
Mcu.UserName=STM32F411CEUx
Mcu.Name=STM32F411C(C-E)Ux
Mcu.Package=UFQFPN48
Mcu.IP0=SYS
Mcu.IP1=USART1
Mcu.IP2=DMA
Mcu.IPNb=3
Mcu.Pin0=PA9
Mcu.Pin1=PB7
Mcu.Pin2=PA13
Mcu.Pin3=PA14
Mcu.PinsNb=4
PA9.Signal=USART1_TX
PB7.Signal=USART1_RX
PA13.Signal=SYS_JTMS-SWDIO
PA14.Signal=SYS_JTCK-SWCLK
Dma.Request0=USART1_RX
Dma.RequestsNb=1
Dma.USART1_RX.0.Instance=DMA2_Stream2
"""


def write_ioc(tmp_path: Path, contents: str, name: str = "input.ioc") -> Path:
    path = tmp_path / name
    path.write_text(contents, encoding="utf-8")
    return path


def test_f411_ioc_identity_swd_and_dma(tmp_path):
    base = write_ioc(tmp_path, IOC, "base.ioc")
    correct = check_mcu_resources_from_ioc(base, baseline_ioc_path=base)
    assert correct.baseline_compared
    assert not correct.coverage_gaps

    def gate(candidate, result, rc=0):
        structure = {
            "schema_version": "1.0", "tool": "check_ioc", "read_only": True,
            "status": "no_structural_issues", "exit_code": 0, "issues": [],
            "diff": {"reliable": True}, "upstream_hashes": result.upstream_hashes,
        }
        structure["artifact_sha256"] = canonical_sha256(structure)
        resources = build_envelope(
            stage="check_resources", tier="hard_fact", status="FAIL" if rc else "CONDITIONAL_PASS",
            data={**result.to_dict(), "exit_code": rc}, upstream_hashes=result.upstream_hashes,
        )
        return evaluate_pre_generation_gate(
            0, structure, rc, resources, candidate_path=candidate, baseline_path=base
        )

    assert gate(base, correct)["decision"] == "ALLOW"
    bad = write_ioc(tmp_path, IOC + "Dma.USART1_RX.0.Channel=DMA_CHANNEL_3\n")
    result = check_mcu_resources_from_ioc(bad, baseline_ioc_path=base)
    assert codes(result) == {"dma_mux_channel_mismatch"}
    assert gate(bad, result, 1)["decision"] == "FAIL"
    missing_dma = write_ioc(tmp_path, IOC.replace("Dma.USART1_RX.0.Instance=DMA2_Stream2\n", ""))
    incomplete = check_mcu_resources_from_ioc(missing_dma, baseline_ioc_path=base)
    assert gate(missing_dma, incomplete)["decision"] == "BLOCK"
    swd = write_ioc(tmp_path, IOC.replace("SYS_JTCK-SWCLK", "GPIO_Output"))
    assert codes(check_mcu_resources_from_ioc(swd)) == {"protected_pin_reassigned"}


@pytest.mark.parametrize("text", [
    IOC.replace("Mcu.CPN=STM32F411CEU6\n", "").replace("Mcu.UserName=STM32F411CEUx\n", ""),
    IOC.replace("Mcu.Package=UFQFPN48", "Mcu.Package=LQFP48"),
    IOC.replace("Mcu.CPN=STM32F411CEU6", "Mcu.CPN=STM32F411RET6"),
])
def test_f411_ioc_rejects_ambiguous_or_conflicting_identity(tmp_path, text):
    assert not check_mcu_resources_from_ioc(write_ioc(tmp_path, text)).verified_profile


def test_f411_ioc_checks_unbound_peripherals_and_exti_line_number(tmp_path):
    absent_ip = IOC.replace("Mcu.IP2=DMA", "Mcu.IP2=USART3")
    assert codes(check_mcu_resources_from_ioc(write_ioc(tmp_path, absent_ip))) == {
        "unsupported_peripheral_on_mcu"
    }
    wrong_exti = IOC.replace("PB7.Signal=USART1_RX", "PB7.Signal=GPIO_EXTI5")
    assert codes(check_mcu_resources_from_ioc(write_ioc(tmp_path, wrong_exti))) == {
        "exti_pin_line_mismatch"
    }
