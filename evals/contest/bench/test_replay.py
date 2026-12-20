"""T06. Exercise a host-only Dock boot and reject unusable evidence."""

import hashlib
import json
import shutil
import subprocess
from dataclasses import dataclass, replace
from itertools import pairwise
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FW = ROOT / "firmware/dock_v2_f103"
REFERENCE = json.loads((HERE.parent / "engineering/measurements.json").read_bytes())
EXPECTED = (HERE.parent / "fixtures/subset-4.txt").read_bytes().replace(b"\n", b"\r\n")


@dataclass(frozen=True)
class Capture:
    board: str
    run: str
    clock: str
    channel: str
    idle: int
    end: int
    events: tuple[tuple[int, int], ...]


def windows(record: Capture, run: str) -> tuple[bytes, bytes]:
    """Only compare two windows of one complete, time-aligned synthetic boot."""
    if record.board != "DockV2-F103":
        raise ValueError("board")
    if record.run != run:
        raise ValueError("stale")
    if record.channel != "J_UART1.3-TX":
        raise ValueError("channel")
    if record.clock != "mock-ms":
        raise ValueError("clock")
    if not record.events:
        raise ValueError("empty")
    times = [t for t, _ in record.events]
    if times[0] < 0 or times[-1] > record.end or any(a >= b for a, b in pairwise(times)):
        raise ValueError("timeline")
    if record.idle <= 0 or record.end - record.idle != 1000:
        raise ValueError("window")
    # The last TX can share the tick of entry into the first idle delay.
    early = bytes(b for t, b in record.events if t <= record.idle)
    if early != EXPECTED:
        raise ValueError("incomplete or altered boot")
    return early, bytes(b for t, b in record.events if t > record.idle)


@pytest.fixture(scope="module")
def capture(tmp_path_factory: pytest.TempPathFactory) -> Capture:
    # The reference BIN is never executed here. Bind its inputs to the T05 baseline.
    for name, digest in REFERENCE["inputs"].items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
    inputs = json.loads((HERE.parent / "fixtures/inputs.json").read_bytes())
    for name in [*inputs["cases"]["PUB-2-B"].values(), "evals/contest/fixtures/subset-4.txt"]:
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == inputs["sha256"][name]
    cc = shutil.which("clang") or shutil.which("gcc") or shutil.which("cc")
    assert cc, "This explicit offline bench requires a host C compiler."
    work = tmp_path_factory.mktemp("bench")
    exe = work / "replay.exe"
    subprocess.run(
        [
            cc,
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Wshadow",
            "-Wstrict-prototypes",
            "-DSCHFIRM_HOST_TEST",
            f"-I{FW / 'inc'}",
            f"-I{FW / 'tests'}",
            f"-I{FW / 'src'}",
            HERE / "host_replay.c",
            FW / "src/app_selftest.c",
            *sorted((FW / "src").glob("drv_*.c")),
            "-o",
            exe,
        ],
        cwd=work,
        timeout=60,
        check=True,
    )
    records = []
    for run in ("boot-a", "boot-b"):
        folder = work / run
        folder.mkdir()
        proc = subprocess.run(
            [exe, run],
            cwd=folder,
            timeout=10,
            check=False,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        print(proc.stdout)
        payload = (folder / "events.csv").read_bytes()
        print("events.csv SHA-256", hashlib.sha256(payload).hexdigest())
        rows = payload.decode("ascii").splitlines()
        board, actual_run, clock, channel = rows[0].split(",")
        assert actual_run == run
        idle, end = map(int, rows[-1].split(","))
        events = tuple((int(t), int(b)) for t, b in (r.split(",") for r in rows[1:-1]))
        records.append(Capture(board, actual_run, clock, channel, idle, end, events))
    assert replace(records[1], run="boot-a") == records[0]
    return records[0]


def test_boot_and_late_window(capture: Capture) -> None:
    early, late = windows(capture, "boot-a")
    assert len(early) == len(EXPECTED) and not late
    print(
        "first/last TX, idle, end, bytes",
        capture.events[0][0],
        capture.events[-1][0],
        capture.idle,
        capture.end,
        len(early),
    )
    # A later TX must be visible even when the startup bytes were correct.
    extra = replace(capture, events=capture.events + ((capture.idle + 1, 65),))
    assert windows(extra, "boot-a")[1] == b"A"


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({"events": ()}, "empty"),
        ({"board": "V7"}, "board"),
        ({"run": "previous"}, "stale"),
        ({"clock": "scope-unsynced"}, "clock"),
        ({"channel": "J_UART1.4-RX"}, "channel"),
        ({"end": 0}, "timeline"),
    ],
)
def test_reject_unusable_capture(capture: Capture, change: dict, reason: str) -> None:
    with pytest.raises(ValueError, match=reason):
        windows(replace(capture, **change), "boot-a")


def test_truncated_record(capture: Capture) -> None:
    with pytest.raises(ValueError, match="timeline"):
        windows(replace(capture, events=capture.events[::-1]), "boot-a")
    with pytest.raises(ValueError, match="incomplete"):
        windows(replace(capture, events=capture.events[:-1]), "boot-a")
    with pytest.raises(ValueError, match="window"):
        windows(replace(capture, end=capture.end - 1), "boot-a")
