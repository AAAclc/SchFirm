from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "skills" / "schfirm" / "scripts" / "check_ioc.py"

BASE_F103_IOC = """\
#MicroXplorer Configuration settings - do not modify
File.Version=6
KeepUserPlacement=false
Mcu.Family=STM32F1
Mcu.IP0=DMA
Mcu.IP1=NVIC
Mcu.IP2=RCC
Mcu.IP3=SYS
Mcu.IP4=USART1
Mcu.IPNb=5
Mcu.Name=STM32F103C(8-B)Tx
Mcu.Package=LQFP48
Mcu.Pin0=PC13-TAMPER-RTC
Mcu.Pin1=PD0-OSC_IN
Mcu.Pin2=PD1-OSC_OUT
Mcu.Pin3=PA9
Mcu.Pin4=PA10
Mcu.Pin5=PA13
Mcu.Pin6=PA14
Mcu.Pin7=VP_SYS_VS_Systick
Mcu.PinsNb=8
Mcu.UserConstants=
Mcu.UserName=STM32F103C8Tx
MxCube.Version=6.12.0
MxDb.Version=DB.6.0.120
PA10.Mode=Asynchronous
PA10.Signal=USART1_RX
PA13.Signal=SYS_JTMS-SWDIO
PA14.Signal=SYS_JTCK-SWCLK
PA9.Mode=Asynchronous
PA9.Signal=USART1_TX
PC13-TAMPER-RTC.GPIOParameters=GPIO_Label
PC13-TAMPER-RTC.GPIO_Label=LED
PC13-TAMPER-RTC.Locked=true
PC13-TAMPER-RTC.Signal=GPIO_Output
PD0-OSC_IN.Signal=RCC_OSC_IN
PD1-OSC_OUT.Signal=RCC_OSC_OUT
VP_SYS_VS_Systick.Mode=SysTick
VP_SYS_VS_Systick.Signal=SYS_VS_Systick
Dma.Request0=USART1_TX
Dma.Request1=USART1_RX
Dma.RequestsNb=2
Dma.USART1_RX.1.Direction=DMA_PERIPH_TO_MEMORY
Dma.USART1_RX.1.Instance=DMA1_Channel5
Dma.USART1_TX.0.Direction=DMA_MEMORY_TO_PERIPH
Dma.USART1_TX.0.Instance=DMA1_Channel4
"""


def run_cli(*args: str) -> tuple[int, dict[str, Any], str, str]:
    """Run check_ioc.py with -I -B -S and parse JSON output."""
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(SCRIPT_PATH), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    report = json.loads(proc.stdout)
    return proc.returncode, report, proc.stdout, proc.stderr


def assert_no_local_paths(stdout: str, *paths: Path) -> None:
    """Ensure local filesystem paths are never leaked in the JSON report."""
    for path in paths:
        resolved = path.resolve()
        for candidate in (
            str(path),
            str(resolved),
            path.as_posix(),
            resolved.as_posix(),
            str(path).replace("\\", "\\\\"),
            str(resolved).replace("\\", "\\\\"),
        ):
            assert candidate not in stdout


def issue_codes(report: dict[str, Any]) -> set[str]:
    return {item["code"] for item in report["issues"]}


def test_valid_minimal_f103_baseline_and_readonly_scope(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_base.ioc"
    raw_before = BASE_F103_IOC.encode("utf-8")
    ioc_path.write_bytes(raw_before)

    code, report, stdout, _ = run_cli(str(ioc_path))

    assert code == 0
    assert report["exit_code"] == 0
    assert report["status"] == "no_structural_issues"
    assert report["read_only"] is True
    assert report["input"] == {"filename": "f103_base.ioc"}
    assert report["scope"]["mode"] == "offline_text_structure_only"
    assert report["scope"]["read_only"] is True
    assert report["scope"]["device_availability_verdict"] == "not_evaluated"
    assert report["issues"] == []
    assert report["unknown_entries"] == []
    assert report["summary"]["ip_declared_count"] == 5
    assert report["summary"]["ip_indexed_count"] == 5
    assert report["summary"]["pin_declared_count"] == 8
    assert report["summary"]["pin_indexed_count"] == 8
    assert report["summary"]["physical_pin_count"] == 7
    assert report["summary"]["virtual_pin_count"] == 1
    assert report["summary"]["dma_declared_count"] == 2
    assert report["summary"]["dma_indexed_count"] == 2
    assert ioc_path.read_bytes() == raw_before
    assert_no_local_paths(stdout, tmp_path, ioc_path, SCRIPT_PATH)


def test_utf8_bom_crlf_and_comments_handled(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_bom_crlf.ioc"
    content = (
        "# Header comment with trailing slash should not continue \\\n"
        "! Bang style comment\n"
        "\n" + BASE_F103_IOC
    ).replace("\n", "\r\n")
    ioc_path.write_bytes(b"\xef\xbb\xbf" + content.encode("utf-8"))

    code, report, stdout, _ = run_cli(str(ioc_path))

    assert code == 0
    assert report["format"]["has_utf8_bom"] is True
    assert report["format"]["line_ending"] == "crlf"
    assert report["format"]["comment_line_count"] == 3
    assert report["format"]["blank_line_count"] == 1
    assert report["issues"] == []
    assert_no_local_paths(stdout, tmp_path, ioc_path)


def test_cubemx_escapes_continuations_and_unknown_entries_preserved(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_escapes.ioc"
    text = (
        "File.Version=6\n"
        "Mcu.Family=STM32F1\n"
        "Mcu.IP0=SYS\n"
        "Mcu.IPNb=1\n"
        "Mcu.Pin0=PA15 (JTDI)\n"
        "Mcu.Pin1=PC13-TAMPER-RTC\n"
        "Mcu.PinsNb=2\n"
        "PA15\\ (JTDI).Signal=SYS_JTDI\n"
        "PC13-TAMPER-RTC.Signal=GPIO_Output\n"
        "PC13-TAMPER-RTC.GPIO_Label=LED\\u0031\\=OK\\\\1\n"
        "NVIC.SysTick_IRQn=true\\:15\\:0\\\n"
        "   \\:false\n"
        "Custom.Path=C\\:\\\\work\\\\\n"
        "Custom.Tag=rev\\ B\n"
        "PA15\\ (JTDI).CustomNote=keep\\:me\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 0
    assert report["issues"] == []
    unknown = report["unknown_entries"]
    assert {item["key"] for item in unknown} == {
        "Custom.Path",
        "Custom.Tag",
        "PA15 (JTDI).CustomNote",
    }
    assert all("value" not in item for item in unknown)
    assert "work" not in json.dumps(unknown)
    assert report["summary"]["unknown_entry_count"] == 3
    assert report["summary"]["known_unchecked_entry_count"] >= 1


def test_duplicate_keys_detected(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_dup_keys.ioc"
    text = BASE_F103_IOC + "PA9.Signal=USART1_TX\n" + "Custom.Flag=alpha\n" + "Custom.Flag=beta\n"
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, stdout, _ = run_cli(str(ioc_path))

    assert code == 1
    assert report["status"] == "structural_conflict"
    dup_issues = [item for item in report["issues"] if item["code"] == "DUPLICATE_KEY"]
    dup_by_key = {item["details"]["key"]: item for item in dup_issues}
    assert set(dup_by_key.keys()) == {"PA9.Signal", "Custom.Flag"}
    assert dup_by_key["PA9.Signal"]["details"]["values_differ"] is False
    assert dup_by_key["Custom.Flag"]["details"]["values_differ"] is True
    assert len(dup_by_key["Custom.Flag"]["lines"]) == 2
    assert_no_local_paths(stdout, tmp_path, ioc_path)


def test_ip_and_pin_count_mismatches_and_index_errors(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_counts_bad.ioc"
    text = (
        "Mcu.IP0=RCC\n"
        "Mcu.IP2=SYS\n"
        "Mcu.IPNb=2\n"
        "Mcu.Pin0=PA9\n"
        "Mcu.Pin01=PA10\n"
        "Mcu.PinsNb=2\n"
        "PA9.Signal=USART1_TX\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    codes = issue_codes(report)
    assert "MISSING_INDEX" in codes
    assert "INDEX_OUT_OF_RANGE" in codes
    assert "INVALID_INDEX" in codes
    assert "COUNT_MISMATCH" in codes


def test_missing_count_key_and_duplicate_ip(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_missing_nb.ioc"
    text = "Mcu.IP0=USART1\nMcu.IP1=USART1\nMcu.Pin0=PA9\nPA9.Signal=USART1_TX\n"
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    codes = issue_codes(report)
    assert "MISSING_COUNT_KEY" in codes
    assert "DUPLICATE_IP_ENTRY" in codes


@pytest.mark.parametrize(
    ("pin_a", "pin_b", "sig_key_a", "sig_key_b", "expected_base"),
    [
        ("PC13", "PC13-TAMPER-RTC", "PC13.Signal", "PC13-TAMPER-RTC.Signal", "PC13"),
        (
            "PD0-OSC_IN",
            "PD0-OSC_IN (PD0)",
            "PD0-OSC_IN.Signal",
            "PD0-OSC_IN\\ (PD0).Signal",
            "PD0",
        ),
        ("PA15", "PA15 (JTDI)", "PA15.Signal", "PA15\\ (JTDI).Signal", "PA15"),
    ],
)
def test_duplicate_physical_pins_with_aliases(
    tmp_path: Path,
    pin_a: str,
    pin_b: str,
    sig_key_a: str,
    sig_key_b: str,
    expected_base: str,
) -> None:
    ioc_path = tmp_path / "f103_dup_pin.ioc"
    text = (
        f"Mcu.Pin0={pin_a}\n"
        f"Mcu.Pin1={pin_b}\n"
        "Mcu.PinsNb=2\n"
        f"{sig_key_a}=GPIO_Output\n"
        f"{sig_key_b}=GPIO_Input\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    dup_pins = [item for item in report["issues"] if item["code"] == "DUPLICATE_PHYSICAL_PIN"]
    assert len(dup_pins) == 1
    assert dup_pins[0]["details"]["physical_pin"] == expected_base


def test_legal_virtual_pins_and_distinct_similar_pins_not_false_positive(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_virtual_pins.ioc"
    text = (
        "Mcu.Pin0=PA0\n"
        "Mcu.Pin1=PA0_C\n"
        "Mcu.Pin2=PA1\n"
        "Mcu.Pin3=PA10\n"
        "Mcu.Pin4=VP_SYS_VS_Systick\n"
        "Mcu.Pin5=VP_TIM2_VS_ClockSourceINT\n"
        "Mcu.Pin6=VP_TIM2_VS_no_output1\n"
        "Mcu.Pin7=VP_ADC1_VS_Temp\n"
        "Mcu.Pin8=VP_ADC1_VS_Vrefint\n"
        "Mcu.PinsNb=9\n"
        "PA0.Signal=GPIO_Input\n"
        "PA0_C.Signal=ADC1_IN0\n"
        "PA1.Signal=GPIO_Output\n"
        "PA10.Signal=USART1_RX\n"
        "VP_SYS_VS_Systick.Signal=SYS_VS_Systick\n"
        "VP_TIM2_VS_ClockSourceINT.Signal=TIM2_VS_ClockSourceINT\n"
        "VP_TIM2_VS_no_output1.Signal=TIM2_VS_no_output1\n"
        "VP_ADC1_VS_Temp.Signal=ADC1_VS_Temp\n"
        "VP_ADC1_VS_Vrefint.Signal=ADC1_VS_Vrefint\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 0
    assert report["issues"] == []
    assert report["summary"]["physical_pin_count"] == 4
    assert report["summary"]["virtual_pin_count"] == 5


def test_duplicate_virtual_pin_is_distinct_from_physical_pin_conflict(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_dup_vpin.ioc"
    text = (
        "Mcu.Pin0=VP_SYS_VS_Systick\n"
        "Mcu.Pin1=VP_SYS_VS_Systick\n"
        "Mcu.PinsNb=2\n"
        "VP_SYS_VS_Systick.Signal=SYS_VS_Systick\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    codes = issue_codes(report)
    assert "DUPLICATE_VIRTUAL_PIN" in codes
    assert "DUPLICATE_PHYSICAL_PIN" not in codes


def test_pin_and_signal_consistency_mismatches(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_signal_mismatch.ioc"
    text = (
        "Mcu.Pin0=PD0-OSC_IN\n"
        "Mcu.Pin1=PA9\n"
        "Mcu.Pin2=PA10\n"
        "Mcu.PinsNb=3\n"
        "PD0.Signal=RCC_OSC_IN\n"
        "PA9.Signal=\n"
        "PB6.Signal=I2C1_SCL\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    codes = issue_codes(report)
    assert "PIN_MISSING_SIGNAL" in codes
    assert "SIGNAL_UNDECLARED_PIN" in codes
    assert "EMPTY_PIN_SIGNAL" in codes

    undeclared = {
        item["details"]["pin"]: item
        for item in report["issues"]
        if item["code"] == "SIGNAL_UNDECLARED_PIN"
    }
    assert undeclared["PD0"]["details"]["declared_aliases_for_physical_pin"] == ["PD0-OSC_IN"]
    assert "PB6" in undeclared


def test_dma_missing_items_orphan_and_name_mismatch(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_dma_missing.ioc"
    text = (
        "Dma.Request0=USART1_TX\n"
        "Dma.Request1=USART1_RX\n"
        "Dma.RequestsNb=3\n"
        "Dma.USART1_TX.0.Direction=DMA_MEMORY_TO_PERIPH\n"
        "Dma.SPI2_TX.0.Instance=DMA1_Channel5\n"
        "Dma.USART1_RX.1.Instance=\n"
        "Dma.SPI1_TX.2.Instance=DMA1_Channel3\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    codes = issue_codes(report)
    assert "COUNT_MISMATCH" in codes
    assert "MISSING_INDEX" in codes
    assert "DMA_MISSING_INSTANCE" in codes
    assert "DMA_EMPTY_INSTANCE" in codes
    assert "DMA_ORPHAN_REQUEST_CONFIG" in codes
    assert "DMA_REQUEST_NAME_MISMATCH" in codes


def test_dma_channel_reuse_conflict(tmp_path: Path) -> None:
    ioc_path = tmp_path / "f103_dma_channel_conflict.ioc"
    text = (
        "Dma.Request0=USART1_TX\n"
        "Dma.Request1=SPI2_RX\n"
        "Dma.RequestsNb=2\n"
        "Dma.USART1_TX.0.Instance=DMA1_Channel4\n"
        "Dma.SPI2_RX.1.Instance=DMA1_Channel4\n"
    )
    ioc_path.write_text(text, encoding="utf-8", newline="\n")

    code, report, _, _ = run_cli(str(ioc_path))

    assert code == 1
    conflicts = [item for item in report["issues"] if item["code"] == "DMA_INSTANCE_CONFLICT"]
    assert len(conflicts) == 1
    assert conflicts[0]["details"]["instance"] == "DMA1_Channel4"
    assert conflicts[0]["details"]["resource_kind"] == "channel"
    assert len(conflicts[0]["details"]["usages"]) == 2


def test_dma_stream_reuse_conflict_and_valid_shared_mux_channel(tmp_path: Path) -> None:
    conflict_path = tmp_path / "dma_stream_conflict.ioc"
    conflict_path.write_text(
        "Dma.Request0=USART1_TX\n"
        "Dma.Request1=SPI1_TX\n"
        "Dma.RequestsNb=2\n"
        "Dma.USART1_TX.0.Instance=DMA2_Stream7\n"
        "Dma.SPI1_TX.1.Instance=DMA2_Stream7\n",
        encoding="utf-8",
        newline="\n",
    )

    code, report, _, _ = run_cli(str(conflict_path))
    assert code == 1
    conflicts = [item for item in report["issues"] if item["code"] == "DMA_INSTANCE_CONFLICT"]
    assert len(conflicts) == 1
    assert conflicts[0]["details"]["instance"] == "DMA2_Stream7"
    assert conflicts[0]["details"]["resource_kind"] == "stream"

    valid_path = tmp_path / "dma_stream_valid.ioc"
    valid_path.write_text(
        "Dma.Request0=USART1_TX\n"
        "Dma.Request1=USART1_RX\n"
        "Dma.Request2=MEMTOMEM\n"
        "Dma.Request3=MEMTOMEM\n"
        "Dma.RequestsNb=4\n"
        "Dma.USART1_TX.0.Channel=DMA_CHANNEL_4\n"
        "Dma.USART1_TX.0.Instance=DMA2_Stream7\n"
        "Dma.USART1_RX.1.Channel=DMA_CHANNEL_4\n"
        "Dma.USART1_RX.1.Instance=DMA2_Stream2\n"
        "Dma.MEMTOMEM.2.Instance=DMA1_Channel1\n"
        "Dma.MEMTOMEM.3.Instance=DMA1_Channel2\n",
        encoding="utf-8",
        newline="\n",
    )

    code_ok, report_ok, _, _ = run_cli(str(valid_path))
    assert code_ok == 0
    assert report_ok["issues"] == []


def test_input_and_read_errors_return_exit_2_without_leaking_paths(tmp_path: Path) -> None:
    missing = tmp_path / "missing.ioc"
    code, report, stdout, _ = run_cli(str(missing))
    assert code == 2
    assert report["status"] == "input_error"
    assert report["input"] == {"filename": "missing.ioc"}
    assert "INPUT_NOT_FOUND" in issue_codes(report)
    assert_no_local_paths(stdout, tmp_path, missing)

    code_dir, report_dir, stdout_dir, _ = run_cli(str(tmp_path))
    assert code_dir == 2
    assert "INPUT_IS_DIRECTORY" in issue_codes(report_dir)
    assert_no_local_paths(stdout_dir, tmp_path)

    bad_utf8 = tmp_path / "bad_utf8.ioc"
    bad_utf8.write_bytes(b"Mcu.Name=\xff\xfe\n")
    code_utf8, report_utf8, stdout_utf8, _ = run_cli(str(bad_utf8))
    assert code_utf8 == 2
    assert "INVALID_UTF8" in issue_codes(report_utf8)
    assert_no_local_paths(stdout_utf8, tmp_path, bad_utf8)

    binary = tmp_path / "binary.ioc"
    binary.write_bytes(b"Mcu.Name=F103\x00\n")
    code_bin, report_bin, _, _ = run_cli(str(binary))
    assert code_bin == 2
    assert "BINARY_FILE" in issue_codes(report_bin)

    empty = tmp_path / "empty.ioc"
    empty.write_text("# comment only\n\n", encoding="utf-8", newline="\n")
    code_empty, report_empty, _, _ = run_cli(str(empty))
    assert code_empty == 2
    assert "EMPTY_INPUT" in issue_codes(report_empty)

    malformed = tmp_path / "malformed.ioc"
    malformed.write_text("Mcu.Name=STM32F103\nnot a valid entry\n", encoding="utf-8", newline="\n")
    code_bad, report_bad, _, _ = run_cli(str(malformed))
    assert code_bad == 2
    assert "MALFORMED_LINE" in issue_codes(report_bad)

    code_cli, report_cli, stdout_cli, _ = run_cli()
    assert code_cli == 2
    assert "CLI_USAGE_ERROR" in issue_codes(report_cli)
    assert_no_local_paths(stdout_cli, SCRIPT_PATH, REPO_ROOT)


@pytest.mark.parametrize("bad_value", ["9999999999", "1" * 5000])
def test_bad_count_is_bounded(tmp_path, bad_value):
    src = tmp_path / "count.ioc"
    src.write_text(BASE_F103_IOC.replace("Mcu.IPNb=5", "Mcu.IPNb=" + bad_value), encoding="utf8")
    code, _, stdout, _ = run_cli(str(src))
    assert code in (1, 2)
    assert len(stdout) < 8000


def test_unknown_values_private_and_empty_project_is_not_pass(tmp_path):
    src = tmp_path / "only.ioc"
    src.write_text("Custom.LocalPath=/private/local/repo/example.txt" + chr(10), encoding="utf8")
    code, _, stdout, _ = run_cli(str(src))
    assert code == 2 and "/private/" not in stdout
    src.write_text(
        BASE_F103_IOC + "ProjectManager.ToolChainLocation=/private/local", encoding="utf8"
    )
    code, report, stdout, _ = run_cli(str(src))
    assert code == 0 and "/private/" not in stdout
    assert any(item["code"] == "ABSOLUTE_PATH_IN_IOC" for item in report.get("advisories", []))


def test_p1_t2_check_ioc_new_invariants_and_bad_examples(tmp_path: Path) -> None:
    # 1. DMA requests present while DMA missing from Mcu.IP*
    no_dma_ip = tmp_path / "no_dma_ip.ioc"
    no_dma_ip.write_text(
        BASE_F103_IOC.replace("Mcu.IP0=DMA\n", "")
        .replace("Mcu.IP1=NVIC\n", "Mcu.IP0=NVIC\n")
        .replace("Mcu.IP2=RCC\n", "Mcu.IP1=RCC\n")
        .replace("Mcu.IP3=SYS\n", "Mcu.IP2=SYS\n")
        .replace("Mcu.IP4=USART1\n", "Mcu.IP3=USART1\n")
        .replace("Mcu.IPNb=5", "Mcu.IPNb=4"),
        encoding="utf-8",
    )
    code, rep, _, _ = run_cli(str(no_dma_ip))
    assert code == 1 and "DMA_IP_NOT_DECLARED" in issue_codes(rep)

    # 2. KeepUserCode=false and SH count mismatch
    bad_meta = tmp_path / "bad_meta.ioc"
    bad_meta.write_text(
        BASE_F103_IOC
        + "ProjectManager.KeepUserCode=false\n"
        + "SH.S_TIM2_CH1_ETR.0=TIM2_CH1,Encoder_Interface\n"
        + "SH.S_TIM2_CH1_ETR.ConfNb=2\n",
        encoding="utf-8",
    )
    code2, rep2, _, _ = run_cli(str(bad_meta))
    assert code2 == 1
    codes2 = issue_codes(rep2)
    assert "KEEP_USER_CODE_DISABLED" in codes2
    assert "SH_COUNT_MISMATCH" in codes2
    assert "SH_UNDECLARED_SIGNAL" in codes2

    # 3. IPParameters bidirectional inconsistency
    bad_ip_param = tmp_path / "bad_ip_param.ioc"
    bad_ip_param.write_text(
        BASE_F103_IOC
        + "USART1.BaudRate=57600\n"
        + "USART1.Parity=UART_PARITY_NONE\n"
        + "USART1.IPParameters=BaudRate,MissingKey\n",
        encoding="utf-8",
    )
    code3, rep3, _, _ = run_cli(str(bad_ip_param))
    assert code3 == 0
    adv_codes = {a["code"] for a in rep3.get("advisories", [])}
    assert "IP_PARAMETER_UNLISTED" in adv_codes
    assert "IP_PARAMETER_MISSING_VALUE" in adv_codes

    # 4. f103_bad_conflicts.ioc detects EXTI_LINE_CONFLICT and SWD_PIN_REPURPOSED
    bad_ex = REPO_ROOT / "skills" / "schfirm" / "examples" / "f103_bad_conflicts.ioc"
    code4, rep4, _, _ = run_cli(str(bad_ex))
    assert code4 == 1
    assert "EXTI_LINE_CONFLICT" in issue_codes(rep4)
    assert "SWD_PIN_REPURPOSED" in issue_codes(rep4)

    # 5. Unknown MCU family must NOT extrapolate F103 PA13/PA14 SWD rule
    unk_mcu = tmp_path / "unknown_mcu.ioc"
    unk_mcu.write_text(
        "Mcu.Family=STM32Z9\nMcu.Name=STM32Z999XX\nMcu.IP0=SYS\nMcu.IPNb=1\n"
        "Mcu.Pin0=PA13\nMcu.PinsNb=1\nPA13.Signal=GPIO_Output\n",
        encoding="utf-8",
    )
    code5, rep5, _, _ = run_cli(str(unk_mcu))
    assert code5 == 0
    assert "SWD_PIN_REPURPOSED" not in issue_codes(rep5)


def test_p1_t2_check_ioc_diff_mode_and_examples_fixed(tmp_path: Path) -> None:
    orig = tmp_path / "orig.ioc"
    mod = tmp_path / "mod.ioc"
    orig.write_text(
        BASE_F103_IOC
        + "USART1.BaudRate=9600\nUSART1.IPParameters=BaudRate\n"
        + "ProjectManager.ToolChainLocation=/secret/orig\n",
        encoding="utf-8",
    )
    mod.write_text(
        BASE_F103_IOC
        + "USART1.BaudRate=57600\nUSART1.IPParameters=BaudRate\n"
        + "ProjectManager.ToolChainLocation=/secret/new\n",
        encoding="utf-8",
    )
    code, rep, stdout, _ = run_cli(str(orig), "--diff", str(mod))
    assert code == 0
    assert "/secret/" not in stdout
    changed = {item["key"]: item for item in rep["diff"]["changed_keys"]}
    assert changed["USART1.BaudRate"]["before"] == "9600"
    assert changed["USART1.BaudRate"]["after"] == "57600"
    assert changed["ProjectManager.ToolChainLocation"]["before"] == "[path omitted]"
    assert changed["ProjectManager.ToolChainLocation"]["after"] == "[path omitted]"
    assert rep["diff"]["added_keys"] == []
    assert rep["diff"]["removed_keys"] == []

    # Fixed examples use SYS_JTCK-SWCLK and clean IPParameters
    for name in ("f103_minimal_base.ioc", "f103_minimal_modified.ioc"):
        ex = REPO_ROOT / "skills" / "schfirm" / "examples" / name
        text = ex.read_text(encoding="utf-8")
        assert "SYS_JTCK-SWCLK" in text
        assert "SYS_JTCLK-SWCLK" not in text
        c, r, _, _ = run_cli(str(ex))
        assert c == 0 and r["issues"] == []


def test_p1_t2_balance_car_ioc_low_unknown_noise() -> None:
    real_ioc = (
        REPO_ROOT / "dist" / "cubemx-balance-car-9c461428" / "input" / "PID_Project_Balance_Car.ioc"
    )
    if not real_ioc.is_file():
        pytest.skip("Optional local historical balance car .ioc not present")
    code, rep, stdout, _ = run_cli(str(real_ioc))
    assert code == 0
    assert rep["summary"]["issue_count"] == 0
    assert rep["summary"]["unknown_entry_count"] <= 5
    assert rep["summary"]["known_unchecked_entry_count"] >= 100
    assert_no_local_paths(stdout, real_ioc)


def test_r1_p1_05_diff_both_inputs(tmp_path: Path) -> None:
    """R1-P1-05：基线或候选任一端存在同值/异值重复键、损坏索引或转义键均拦截，绝不报可信零变化."""
    clean = BASE_F103_IOC + "USART1.BaudRate=9600\nUSART1.IPParameters=BaudRate\n"
    clean_p = tmp_path / "clean.ioc"
    clean_p.write_text(clean, encoding="utf-8")

    # 1. Baseline has trailing same-value duplicate USART1.BaudRate=9600 vs clean candidate -> MUST FAIL!
    base_dup_same = tmp_path / "base_dup_same.ioc"
    base_dup_same.write_text(clean + "USART1.BaudRate=9600\n", encoding="utf-8")
    rc1, rep1, out1, _ = run_cli(str(base_dup_same), "--diff", str(clean_p))
    assert rc1 == 1 and rep1["status"] == "structural_conflict", rep1
    assert any(i["code"] == "DUPLICATE_KEY" for i in rep1["issues"])
    assert rep1["diff"]["reliable"] is False
    assert_no_local_paths(out1, tmp_path, base_dup_same, clean_p)

    # 2. Baseline has differing-value duplicate key -> MUST FAIL!
    base_dup_diff = tmp_path / "base_dup_diff.ioc"
    base_dup_diff.write_text(clean + "USART1.BaudRate=115200\n", encoding="utf-8")
    rc2, rep2, _, _ = run_cli(str(base_dup_diff), "--diff", str(clean_p))
    assert rc2 == 1 and rep2["status"] == "structural_conflict"
    assert rep2["diff"]["reliable"] is False

    # 3. Candidate has duplicate key -> MUST FAIL!
    cand_dup = tmp_path / "cand_dup.ioc"
    cand_dup.write_text(clean + "USART1.BaudRate=57600\n", encoding="utf-8")
    rc3, rep3, _, _ = run_cli(str(clean_p), "--diff", str(cand_dup))
    assert rc3 == 1 and rep3["status"] == "structural_conflict"
    assert rep3["diff"]["reliable"] is False

    # 4. Baseline has broken index (Mcu.IPNb mismatch) -> MUST FAIL!
    base_bad_idx = tmp_path / "base_bad_idx.ioc"
    base_bad_idx.write_text(clean.replace("Mcu.IPNb=5", "Mcu.IPNb=9"), encoding="utf-8")
    rc4, rep4, _, _ = run_cli(str(base_bad_idx), "--diff", str(clean_p))
    assert rc4 == 1 and rep4["status"] == "structural_conflict", rep4
    assert rep4["diff"]["reliable"] is False

    # 4b. Resource-check entrypoint MUST also reject/block on same duplicate-key and broken-index IOCs!
    from schfirm.resource_check import check_mcu_resources_from_ioc

    r_dup_cand = check_mcu_resources_from_ioc(cand_dup)
    assert any(f.code == "duplicate_ioc_key" for f in r_dup_cand.findings), r_dup_cand.to_dict()
    r_dup_base = check_mcu_resources_from_ioc(clean_p, baseline_ioc_path=base_dup_same)
    assert r_dup_base.baseline_compared is False and r_dup_base.verified_profile is False
    r_idx_cand = check_mcu_resources_from_ioc(base_bad_idx)
    assert any(f.code == "ioc_index_mismatch" for f in r_idx_cand.findings), r_idx_cand.to_dict()
    r_idx_base = check_mcu_resources_from_ioc(clean_p, baseline_ioc_path=base_bad_idx)
    assert r_idx_base.baseline_compared is False and r_idx_base.verified_profile is False

    # 5. Duplicate escaped key in candidate -> MUST FAIL!
    esc_txt = clean + "TIM3.Channel-PWM\\ Generation1\\ CH1=TIM_CHANNEL_1\n"
    esc_dup = tmp_path / "esc_dup.ioc"
    esc_dup.write_text(esc_txt + "TIM3.Channel-PWM\\ Generation1\\ CH1=TIM_CHANNEL_1\n", encoding="utf-8")
    rc_ed, rep_ed, _, _ = run_cli(str(clean_p), "--diff", str(esc_dup))
    assert rc_ed == 1 and rep_ed["status"] == "structural_conflict"
    assert rep_ed["diff"]["reliable"] is False

    # 6. Positive control with escaped key & single real baud change -> PASS & reliable=True
    esc_base = tmp_path / "esc_base.ioc"
    esc_mod = tmp_path / "esc_mod.ioc"
    esc_base.write_text(esc_txt, encoding="utf-8")
    esc_mod.write_text(esc_txt.replace("USART1.BaudRate=9600", "USART1.BaudRate=57600"), encoding="utf-8")
    rc5, rep5, _, _ = run_cli(str(esc_base), "--diff", str(esc_mod))
    assert rc5 == 0 and rep5["status"] == "no_structural_issues"
    assert rep5["diff"]["reliable"] is True
    assert rep5["diff"]["change_count"] == 1
