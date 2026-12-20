"""T07 only. Run linked MCU code with synthetic MMIO. No probe, board or flashing."""

import argparse
import csv
import hashlib
import json
from functools import reduce
from operator import xor
from pathlib import Path

import unicorn as uc
from elftools.elf.elffile import ELFFile
from unicorn import arm_const as arm
from unicorn import riscv_const as rv

ROOT = Path(__file__).resolve().parents[3] / "firmware/migration"
TARGETS = {"f103": (64, 20), "ch32v203": (64, 20), "gd32f303": (256, 48)}
ADC, SPI, UART, TIMER = 0x40012400, 0x40013000, 0x40013800, 0x40000000


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def reference(app, seq, row):
    if app == 1:
        jedec = bytes.fromhex(row[0])
        value, check, stall, status, result = map(int, row[1:])
        raw = [0, *jedec, 0, 0, 0, 0, value, check]
        fields = [status, *(bytes(3) if 0 < stall <= 4 else jedec), result]
    elif app == 2:
        a, b, flags, stamp, first, second = map(int, row)
        raw, stall = [a, b], 0
        fields = [flags, stamp & 255, stamp >> 8, first, second]
    else:
        sample, status, filtered, command = map(int, row)
        raw, stall = [sample], 0
        fields = [status, filtered & 255, filtered >> 8 & 255, command & 255, command >> 8 & 255]
    frame = [0xA0 + app, seq & 255, *fields]
    return raw, stall, bytes([*frame, reduce(xor, frame)])


class Device:
    def __init__(self, path, board, app):
        self.riscv = board == "ch32v203"
        rom, ram = TARGETS[board]
        base = 0 if self.riscv else 0x08000000
        self.stop = base + rom * 1024 - 4
        if self.riscv:
            self.cpu = uc.Uc(uc.UC_ARCH_RISCV, uc.UC_MODE_RISCV32)
            self.sp, self.lr, self.pc = rv.UC_RISCV_REG_SP, rv.UC_RISCV_REG_RA, rv.UC_RISCV_REG_PC
        else:
            self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
            self.sp, self.lr, self.pc = arm.UC_ARM_REG_SP, arm.UC_ARM_REG_LR, arm.UC_ARM_REG_PC
        m = self.cpu
        m.mem_map(base, rom * 1024)
        m.mem_map(0x20000000, ram * 1024)
        m.mem_map(0x40000000, 0x30000)
        m.mem_map(0xE0000000, 0x100000)
        with path.open("rb") as file:
            elf = ELFFile(file)
            arch = "EM_RISCV" if self.riscv else "EM_ARM"
            require(elf.elfclass == 32 and elf["e_machine"] == arch, "wrong architecture")
            syms = {
                s.name: s["st_value"] for s in elf.get_section_by_name(".symtab").iter_symbols()
            }
            self.syms = syms
            self.identity = f"spl0{app}_{board}:".encode()
            for seg in elf.iter_segments():
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                    m.mem_write(seg["p_vaddr"], seg.data())
            require(
                m.mem_read(syms["migration_id"], len(self.identity)) == self.identity,
                "wrong target identity",
            )
            if self.riscv:
                m.reg_write(rv.UC_RISCV_REG_GP, syms["__global_pointer$"])
                vector = syms["_vector_base"]
                require(elf["e_entry"] == syms["_start"] == 0, "wrong RISC-V entry")
            else:
                vector = base
                require(self.read(base, 4) == 0x20000000 + ram * 1024, "wrong stack/board")
                require(self.read(base + 4, 4) == elf["e_entry"] == syms["Reset_Handler"], "entry")
            if app == 3:
                name = "TIMER1_IRQHandler" if board == "gd32f303" else "TIM2_IRQHandler"
                require(self.read(vector + 44 * 4, 4) == syms[name], "wrong IRQ vector")
        m.reg_write(self.sp, 0x20000000 + ram * 1024)
        # GPIO inputs power up floating. A missing analog-mode write must be visible.
        m.mem_write(0x40010800, bytes([0x44] * 8))
        m.hook_add(
            uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self.io, begin=0x40000000, end=0x4002FFFF
        )
        self.call("configure")
        require(self.read(TIMER + 40) == 7999, "timer prescaler")
        require(self.read(TIMER + 44) == (99, 19, 9)[app - 1], "timer reload")
        require(self.read(TIMER + 12) == int(app == 3), "IRQ enable")
        require(self.read(UART + 8) == 69, "UART divider")
        require(self.read(UART + 12) & 0x2008 == 0x2008, "UART disabled")
        require(self.read(0x40010804) & 0xF0 == 0x90, "PA9 TX")
        require(self.read(TIMER) & 1, "timer stopped")
        if app == 1:
            require(self.read(SPI) == 0x354, "SPI master /8")
            require(self.read(0x40010802) == 0x9491, "PA4..7")
        else:
            require(self.read(ADC + 8) & 1, "ADC off")
            require(self.read(0x40010800) & (0xFF if app == 2 else 15) == 0, "analog pins")

    def read(self, addr, size=2):
        return int.from_bytes(self.cpu.mem_read(addr, size), "little")

    def call(self, name):
        self.cpu.reg_write(self.lr, self.stop | int(not self.riscv))
        self.cpu.emu_start(self.syms[name], self.stop, count=150000)
        require(self.cpu.reg_read(self.pc) == self.stop, f"{name} failed to return")

    def io(self, cpu, access, addr, size, value, _):
        if access == uc.UC_MEM_WRITE:
            if addr == SPI + 12:
                self.tx.append(value)
            if addr == ADC + 52:
                self.channels.append(value)
            if addr == UART + 4:
                self.output.append(value)
            return
        if addr == UART:
            value = 128
        elif addr == SPI + 8:
            value = 2 if self.stall and self.stall == len(self.tx) else 3
        elif addr == SPI + 12:
            value = self.raw[len(self.tx) - 1]
        elif addr == ADC + 8:
            value = self.read(addr, 4) & ~0x40000C
        elif addr == ADC:
            value = 2 if self.raw[self.channels[-1]] >= 0 else 0
        elif addr == ADC + 76:
            value = self.raw[self.channels[-1]]
        else:
            return
        cpu.mem_write(addr, int(value).to_bytes(size, "little"))

    def step(self, app, seq, row):
        self.raw, self.stall, expected = reference(app, seq, row)
        self.channels, self.tx, self.output = [], [], []
        self.call("cycle")
        if app == 1:
            request = [0x9F, 255, 255, 255, 3, 0, 0, 0, 255, 255]
            count = self.stall or (4 if row[0] != "ef4017" else 10)
            require(self.tx == request[:count], f"SPI transaction {seq}")
        else:
            pair = app == 2 and self.raw[0] >= 0
            require(self.channels == ([0, 1] if pair else [0]), f"ADC order {seq}")
        actual = bytes(self.output)
        if actual != expected:
            offset = next((i for i, b in enumerate(expected) if actual[i : i + 1] != bytes([b])), 8)
            raise ValueError(
                f"S{app} seq={seq} byte={offset} expected={expected.hex()} got={actual.hex()}"
            )
        return actual.hex()


def replay(path, board, app, run):
    cases = ROOT / f"spl0{app}/cases.csv"
    frozen = json.loads(Path(__file__).with_name("measurements.json").read_bytes())
    expected = frozen["inputs"][f"spl0{app}"]
    require(sha(cases) == expected["csv_sha256"], "changed test vectors")
    device = Device(path, board, app)
    with cases.open(encoding="ascii", newline="") as file:
        rows = list(csv.reader(file))[1:]
    frames = [device.step(app, seq, row) for seq, row in enumerate(rows)]
    require(frames and frames == expected["frames_hex"], "changed reference frames")
    stamp = device.identity + sha(cases.with_name("app.c")).encode()
    require(
        device.cpu.mem_read(device.syms["migration_id"], len(stamp)) == stamp,
        "business source does not match linked image",
    )
    return {
        "board": board,
        "app": app,
        "run": run,
        "elf": sha(path),
        "cases": sha(cases),
        "business": sha(cases.with_name("app.c")),
        "frames": frames,
    }


def validate(record, path, board, app, run):
    require(record["run"] == run, "stale run")
    require(record["board"] == board and record["app"] == app, "wrong target")
    require(record["elf"] == sha(path), "wrong artifact")
    require(record["business"] == sha(ROOT / f"spl0{app}/app.c"), "wrong business source")
    require(record["cases"] == sha(ROOT / f"spl0{app}/cases.csv"), "wrong inputs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("run")
    parser.add_argument("boards", nargs="+", choices=TARGETS)
    parser.add_argument("--app", type=int, choices=(1, 2, 3))
    parser.add_argument(
        "--check", action="store_true", help="validate saved records without replacing them"
    )
    args = parser.parse_args()
    for number in [args.app] if args.app else [1, 2, 3]:
        baseline = None
        for target in args.boards:
            key = f"spl0{number}_{target}"
            binary = args.build / key / f"{key}.elf"
            report = binary.with_suffix(".json")
            if args.check:
                previous = json.loads(report.read_bytes())
                validate(previous, binary, target, number, args.run)
            evidence = replay(binary, target, number, args.run)
            validate(evidence, binary, target, number, args.run)
            if baseline is None:
                baseline = evidence["frames"]
            require(evidence["frames"] == baseline, f"different frames {key}")
            if args.check:
                require(previous == evidence, "replay mismatch")
            else:
                report.write_text(json.dumps(evidence, indent=2), encoding="utf-8")
            print(key, evidence["elf"][:16], len(baseline), "frames OK")
