"""Goal F V7 HAL differential replay across STM32F103, CH32V203, and GD32F303.

Executes real linked MCU machine code under Unicorn with synthetic MMIO registers
(RCC/RCU, AFIO, GPIOA/B/C, TIM1-4/TIMER0-3, I2C1/I2C0, USART1/0, USART3/2).
No debug probe, hardware board, or flashing is performed (L2 offline verification only).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import struct
from pathlib import Path
from typing import Any

import unicorn as uc
from elftools.elf.elffile import ELFFile
from unicorn import arm_const as arm
from unicorn import riscv_const as rv

TARGETS: dict[str, tuple[int, int]] = {
    "f103": (64, 20),
    "ch32v203": (64, 20),
    "gd32f303": (256, 48),
}

# Hardware peripheral register base addresses (shared across F103 / CH32V203 / GD32F303).
TIM2_BASE = 0x40000000
TIM3_BASE = 0x40000400
TIM4_BASE = 0x40000800
USART3_BASE = 0x40004800
I2C1_BASE = 0x40005400
AFIO_BASE = 0x40010000
GPIOA_BASE = 0x40010800
GPIOB_BASE = 0x40010C00
GPIOC_BASE = 0x40011000
TIM1_BASE = 0x40012C00
USART1_BASE = 0x40013800
RCC_BASE = 0x40021000

GPIO_BASES = (GPIOA_BASE, GPIOB_BASE, GPIOC_BASE)
V7_SOURCE_RELPATHS = (
    "APP/Src/task_main.c",
    "Lib/Src/Motor.c",
    "Lib/Src/Encoder.c",
    "Lib/Src/zyf_key.c",
)
C3_SATURATION_INPUTS = (0, 1499, -1499, 1500, -1500, 1501, -1501, 2500, -2500)


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def resolve_elf_path(build_root: Path, board: str) -> Path:
    candidates = (
        build_root / f"v7_hal_{board}" / f"v7_hal_{board}.elf",
        build_root / f"build_{board}" / f"v7_hal_{board}.elf",
        build_root / board / f"v7_hal_{board}.elf",
    )
    for cand in candidates:
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Missing ELF for board={board} under {build_root}")


class V7Device:
    """Single-case Unicorn instance for one linked V7 HAL ELF."""

    def __init__(self, elf_path: Path, board: str) -> None:
        self.elf_path = elf_path
        self.board = board
        self.riscv = board == "ch32v203"
        rom_kb, ram_kb = TARGETS[board]
        self.base = 0 if self.riscv else 0x08000000
        self.stop = self.base + rom_kb * 1024 - 4

        if self.riscv:
            self.cpu = uc.Uc(uc.UC_ARCH_RISCV, uc.UC_MODE_RISCV32)
            self.sp = rv.UC_RISCV_REG_SP
            self.lr = rv.UC_RISCV_REG_RA
            self.pc = rv.UC_RISCV_REG_PC
            self.arg0 = rv.UC_RISCV_REG_A0
        else:
            self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB | uc.UC_MODE_MCLASS)
            self.sp = arm.UC_ARM_REG_SP
            self.lr = arm.UC_ARM_REG_LR
            self.pc = arm.UC_ARM_REG_PC
            self.arg0 = arm.UC_ARM_REG_R0

        self.cpu.mem_map(self.base, rom_kb * 1024)
        self.cpu.mem_map(0x20000000, ram_kb * 1024)
        self.cpu.mem_map(0x40000000, 0x30000)
        self.cpu.mem_map(0xE0000000, 0x100000)

        self.syms: dict[str, int] = {}
        self.sections: dict[str, int] = {}
        self.identity_prefix = f"v7_hal_{board}:"

        with elf_path.open("rb") as fh:
            elf = ELFFile(fh)
            expected_arch = "EM_RISCV" if self.riscv else "EM_ARM"
            require(
                elf.elfclass == 32 and elf["e_machine"] == expected_arch,
                f"wrong architecture for {board}: got {elf['e_machine']}",
            )
            symtab = elf.get_section_by_name(".symtab")
            require(symtab is not None, "ELF missing .symtab")
            for sym in symtab.iter_symbols():
                if sym.name:
                    self.syms[sym.name] = int(sym["st_value"])
            for sec in elf.iter_sections():
                if sec.name:
                    self.sections[sec.name] = int(sec["sh_size"])

            for seg in elf.iter_segments():
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                    self.cpu.mem_write(seg["p_vaddr"], seg.data())

            require("v7_migration_id" in self.syms, "missing v7_migration_id symbol")
            raw_id = bytes(self.cpu.mem_read(self.syms["v7_migration_id"], 320))
            self.migration_id = raw_id.split(b"\x00", 1)[0].decode("ascii", errors="strict")
            require(
                self.migration_id.startswith(self.identity_prefix),
                f"wrong target identity: expected prefix {self.identity_prefix!r}, got {self.migration_id!r}",
            )
            require("PID_Update" not in self.syms, "dead symbol PID_Update must be gc-collected")

            if self.riscv:
                self.cpu.reg_write(rv.UC_RISCV_REG_GP, self.syms["__global_pointer$"])
                vector_base = self.syms["_vector_base"]
                require(elf["e_entry"] == self.syms["_start"] == 0, "wrong RISC-V entry")
                irq_sym = self.syms["TIM1_UP_IRQHandler"]
            else:
                vector_base = self.base
                require(
                    self.read_u32(self.base) == 0x20000000 + ram_kb * 1024,
                    "wrong stack/board RAM top",
                )
                require(
                    self.read_u32(self.base + 4) == elf["e_entry"] == self.syms["Reset_Handler"],
                    "wrong Arm reset entry",
                )
                irq_name = "TIMER0_UP_IRQHandler" if board == "gd32f303" else "TIM1_UP_IRQHandler"
                irq_sym = self.syms[irq_name]

            # Vector slot 41 = TIM1_UP_IRQHandler (F103/CH32V203) / TIMER0_UP_IRQHandler (GD32F303).
            require(
                self.read_u32(vector_base + 41 * 4) == irq_sym,
                f"wrong slot-41 IRQ vector on {board}",
            )

        self.cpu.reg_write(self.sp, 0x20000000 + ram_kb * 1024)
        self.gpio_idr: dict[int, int] = {
            GPIOA_BASE: 0xFFFF,
            GPIOB_BASE: 0xFFFF,
            GPIOC_BASE: 0xFFFF,
        }
        self.mm_offsets = struct.unpack(
            "<III", bytes(self.cpu.mem_read(self.syms["v7_mm_offsets"], 12))
        )
        self._insn_count = 0
        self._counting = False

        # Power-on reset defaults: RCC HSI ready, GPIO inputs floating.
        # On CH32V20x_D6, 0x40022030 bits[27:24] != 0 selects standard PC13..15 bit positions (MCU_Version=0).
        self.write_u32(RCC_BASE, 0x00000083)
        if self.riscv:
            self.write_u32(0x40022030, 0x01000000)
        for base in GPIO_BASES:
            self.cpu.mem_write(base, bytes([0x44] * 8))

        self.cpu.hook_add(
            uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE,
            self._io_hook,
            begin=0x40000000,
            end=0x4002FFFF,
        )

        # Execute real target clock + peripheral + task initialization.
        self.call("v7_configure")
        self.hw_init = self._verify_hw_init()

    def _code_hook(self, _cpu: Any, _addr: int, _size: int, _data: Any) -> None:
        if self._counting:
            self._insn_count += 1

    def _io_hook(self, cpu: Any, access: int, addr: int, size: int, value: int, _data: Any) -> None:
        if access == uc.UC_MEM_WRITE:
            if addr == RCC_BASE:
                cr = value
                if cr & (1 << 0):
                    cr |= 1 << 1  # HSION -> HSIRDY
                if cr & (1 << 16):
                    cr |= 1 << 17  # HSEON -> HSERDY
                if cr & (1 << 24):
                    cr |= 1 << 25  # PLLON -> PLLRDY
                cpu.mem_write(RCC_BASE, (cr & 0xFFFFFFFF).to_bytes(4, "little"))
                return
            if addr == RCC_BASE + 4:
                sw = value & 0x3
                cfgr = (value & ~0xC) | (sw << 2)  # mirror SW -> SWS
                cpu.mem_write(RCC_BASE + 4, (cfgr & 0xFFFFFFFF).to_bytes(4, "little"))
                return
            for gbase in GPIO_BASES:
                if addr == gbase + 0x10:  # BSRR / BSHR / BOP
                    odr = self.read_u32(gbase + 0x0C)
                    set_bits = value & 0xFFFF
                    reset_bits = (value >> 16) & 0xFFFF
                    odr = (odr | set_bits) & ~reset_bits
                    cpu.mem_write(gbase + 0x0C, (odr & 0xFFFF).to_bytes(4, "little"))
                    return
                if addr == gbase + 0x14:  # BRR / BCR / BC
                    odr = self.read_u32(gbase + 0x0C)
                    odr &= ~(value & 0xFFFF)
                    cpu.mem_write(gbase + 0x0C, (odr & 0xFFFF).to_bytes(4, "little"))
                    return
            return

        # UC_MEM_READ
        for gbase in GPIO_BASES:
            if addr == gbase + 0x08:  # IDR / INDR / ISTAT
                cpu.mem_write(addr, (self.gpio_idr[gbase] & 0xFFFF).to_bytes(size, "little"))
                return
        if addr == RCC_BASE:
            cr = self.read_u32(RCC_BASE)
            if cr & (1 << 0):
                cr |= 1 << 1
            if cr & (1 << 16):
                cr |= 1 << 17
            if cr & (1 << 24):
                cr |= 1 << 25
            cpu.mem_write(RCC_BASE, (cr & 0xFFFFFFFF).to_bytes(size, "little"))
            return
        if addr == RCC_BASE + 4:
            cfgr = self.read_u32(RCC_BASE + 4)
            sw = cfgr & 0x3
            cfgr = (cfgr & ~0xC) | (sw << 2)
            cpu.mem_write(RCC_BASE + 4, (cfgr & 0xFFFFFFFF).to_bytes(size, "little"))
            return
        if addr in (USART1_BASE, USART3_BASE):
            cpu.mem_write(addr, (0x00C0).to_bytes(size, "little"))  # TXE | TC ready

    def read_u16(self, addr: int) -> int:
        return int.from_bytes(self.cpu.mem_read(addr, 2), "little")

    def read_i16(self, addr: int) -> int:
        return int.from_bytes(self.cpu.mem_read(addr, 2), "little", signed=True)

    def read_u32(self, addr: int) -> int:
        return int.from_bytes(self.cpu.mem_read(addr, 4), "little")

    def read_i32(self, addr: int) -> int:
        return int.from_bytes(self.cpu.mem_read(addr, 4), "little", signed=True)

    def read_u8(self, addr: int) -> int:
        return int(self.cpu.mem_read(addr, 1)[0])

    def write_u32(self, addr: int, val: int) -> None:
        self.cpu.mem_write(addr, (val & 0xFFFFFFFF).to_bytes(4, "little"))

    def write_u16(self, addr: int, val: int) -> None:
        self.cpu.mem_write(addr, (val & 0xFFFF).to_bytes(2, "little"))

    def write_u8(self, addr: int, val: int) -> None:
        self.cpu.mem_write(addr, bytes([val & 0xFF]))

    def write_f64(self, addr: int, val: float) -> None:
        self.cpu.mem_write(addr, struct.pack("<d", float(val)))

    def read_f32(self, addr: int) -> float:
        return float(struct.unpack("<f", bytes(self.cpu.mem_read(addr, 4)))[0])

    def call(self, symbol: str, arg0: int | None = None, *, count_insns: bool = False) -> int:
        if arg0 is not None:
            self.cpu.reg_write(self.arg0, arg0 & 0xFFFFFFFF)
        self.cpu.reg_write(self.lr, self.stop | int(not self.riscv))
        self._insn_count = 0
        self._counting = count_insns
        hook_id = self.cpu.hook_add(uc.UC_HOOK_CODE, self._code_hook) if count_insns else None
        try:
            self.cpu.emu_start(self.syms[symbol], self.stop, count=400000)
        finally:
            self._counting = False
            if hook_id is not None:
                self.cpu.hook_del(hook_id)
        require(self.cpu.reg_read(self.pc) == self.stop, f"{self.board}:{symbol} did not return")
        return self._insn_count

    def _verify_hw_init(self) -> dict[str, int]:
        tim1_cr1 = self.read_u16(TIM1_BASE + 0x00)
        tim1_dier = self.read_u16(TIM1_BASE + 0x0C)
        tim1_psc = self.read_u16(TIM1_BASE + 0x28)
        tim1_arr = self.read_u16(TIM1_BASE + 0x2C)

        tim3_cr1 = self.read_u16(TIM3_BASE + 0x00)
        tim3_psc = self.read_u16(TIM3_BASE + 0x28)
        tim3_arr = self.read_u16(TIM3_BASE + 0x2C)
        tim3_ccr1 = self.read_u16(TIM3_BASE + 0x34)
        tim3_ccr2 = self.read_u16(TIM3_BASE + 0x38)

        tim2_cr1 = self.read_u16(TIM2_BASE + 0x00)
        tim4_cr1 = self.read_u16(TIM4_BASE + 0x00)

        afio_mapr = self.read_u32(AFIO_BASE + 0x04)
        i2c1_cr1 = self.read_u16(I2C1_BASE + 0x00)
        i2c1_cr2 = self.read_u16(I2C1_BASE + 0x04)
        usart1_brr = self.read_u16(USART1_BASE + 0x08)
        usart1_cr1 = self.read_u16(USART1_BASE + 0x0C)
        usart3_brr = self.read_u16(USART3_BASE + 0x08)
        usart3_cr1 = self.read_u16(USART3_BASE + 0x0C)

        gpioa_odr = self.read_u16(GPIOA_BASE + 0x0C)
        gpiob_odr = self.read_u16(GPIOB_BASE + 0x0C)
        gpioc_odr = self.read_u16(GPIOC_BASE + 0x0C)

        require(tim1_psc == 71 and tim1_arr == 999, f"{self.board}: TIM1 1kHz mismatch")
        require((tim1_dier & 1) == 1 and (tim1_cr1 & 1) == 1, f"{self.board}: TIM1 IRQ/CEN off")
        require(tim3_psc == 1 and tim3_arr == 3599, f"{self.board}: TIM3 10kHz mismatch")
        require(tim3_ccr1 == 3600 and tim3_ccr2 == 3600, f"{self.board}: TIM3 init CCR != 3600")
        require((tim3_cr1 & 1) == 1, f"{self.board}: TIM3 stopped")
        require((tim2_cr1 & 1) == 1 and (tim4_cr1 & 1) == 1, f"{self.board}: encoders stopped")
        require((afio_mapr & 0x2) == 0x2, f"{self.board}: I2C PB8/PB9 remap not enabled")
        require((i2c1_cr1 & 1) == 1 and (i2c1_cr2 & 0x3F) == 36, f"{self.board}: I2C 36MHz PE off")
        require(usart1_brr == 625 and (usart1_cr1 & 0x200C) == 0x200C, f"{self.board}: diag UART1")
        require(usart3_brr == 3750 and (usart3_cr1 & 0x200C) == 0x200C, f"{self.board}: BT UART3")
        require((gpioa_odr & ((1 << 4) | (1 << 5))) == 0, f"{self.board}: PA4/PA5 brake not LOW")
        require((gpiob_odr & ((1 << 0) | (1 << 1))) == 0, f"{self.board}: PB0/PB1 dir not LOW")
        require((gpioc_odr & (1 << 13)) == 0, f"{self.board}: PC13 LED not LOW")

        return {
            "tim1_psc": tim1_psc,
            "tim1_arr": tim1_arr,
            "tim3_psc": tim3_psc,
            "tim3_arr": tim3_arr,
            "afio_i2c_remap": int((afio_mapr >> 1) & 1),
            "i2c_pclk1_mhz": i2c1_cr2 & 0x3F,
            "usart_diag_brr": usart1_brr,
            "usart_bt_brr": usart3_brr,
        }

    def set_imu(self, pitch: float, gy: float = 0.0, yaw: float = 0.0) -> None:
        mm_addr = self.syms["MM"]
        self.write_f64(mm_addr + self.mm_offsets[0], pitch)
        self.write_f64(mm_addr + self.mm_offsets[1], gy)
        self.write_f64(mm_addr + self.mm_offsets[2], yaw)

    def set_switch(self, val: int) -> None:
        self.write_u8(self.syms["Switch"], val)

    def set_encoders(self, enc1: int, enc2: int) -> None:
        self.write_u16(TIM2_BASE + 0x24, enc1 & 0xFFFF)
        self.write_u16(TIM4_BASE + 0x24, enc2 & 0xFFFF)

    def set_key_up(self, pressed: bool) -> None:
        if pressed:
            self.gpio_idr[GPIOA_BASE] &= ~(1 << 2)
        else:
            self.gpio_idr[GPIOA_BASE] |= 1 << 2

    def motor_pins_and_ccr(self) -> dict[str, int]:
        pa = self.read_u16(GPIOA_BASE + 0x0C)
        pb = self.read_u16(GPIOB_BASE + 0x0C)
        pc = self.read_u16(GPIOC_BASE + 0x0C)
        return {
            "ccr1": self.read_u16(TIM3_BASE + 0x34),
            "ccr2": self.read_u16(TIM3_BASE + 0x38),
            "m1_brk": (pa >> 4) & 1,
            "m2_brk": (pa >> 5) & 1,
            "m1_dir": (pb >> 0) & 1,
            "m2_dir": (pb >> 1) & 1,
            "led_pc13": (pc >> 13) & 1,
        }

    def snapshot(self) -> dict[str, int]:
        out = self.motor_pins_and_ccr()
        out.update(
            {
                "switch": self.read_u8(self.syms["Switch"]),
                "speed_1": self.read_i16(self.syms["speed_1"]),
                "speed_2": self.read_i16(self.syms["speed_2"]),
                "location_1": self.read_i16(self.syms["location_1"]),
                "location_2": self.read_i16(self.syms["location_2"]),
                "enc1_cnt": self.read_u16(TIM2_BASE + 0x24),
                "enc2_cnt": self.read_u16(TIM4_BASE + 0x24),
                "zhili_out": self.read_i32(self.syms["zhili_out"]),
                "sudu_out": self.read_i32(self.syms["sudu_out"]),
                "zhuan_out": self.read_i32(self.syms["zhuan_out"]),
                "pwm_out1": self.read_i32(self.syms["PWM_OUT1"]),
                "pwm_out2": self.read_i32(self.syms["PWM_OUT2"]),
            }
        )
        return out


def run_board_suite(elf_path: Path, board: str) -> dict[str, Any]:
    """Run all frozen V7 HAL cases (C0..C5) on fresh per-case Unicorn VMs."""
    # Cold-boot / freestanding memset regression check (guards against GCC self-recursive memset).
    dev_boot = V7Device(elf_path, board)
    dev_boot.set_switch(1)
    dev_boot.set_imu(12.5, 3.0, -4.0)
    dev_boot.call("v7_reset_state")
    require(dev_boot.read_u8(dev_boot.syms["Switch"]) == 0, f"{board} v7_reset_state failed")
    require(
        bytes(dev_boot.cpu.mem_read(dev_boot.syms["MM"] + dev_boot.mm_offsets[0], 8)) == b"\x00" * 8,
        f"{board} memset(&MM, 0) failed",
    )
    if not dev_boot.riscv:
        # Exercise real Arm Reset_Handler (.data copy + .bss zeroing) up to main().
        bss_start = dev_boot.syms["_bss"]
        bss_end = dev_boot.syms["_end"]
        dev_boot.cpu.mem_write(bss_start, b"\xa5" * (bss_end - bss_start))
        main_stop = dev_boot.syms["main"] & ~1
        dev_boot.cpu.reg_write(dev_boot.sp, 0x20000000 + TARGETS[board][1] * 1024)
        dev_boot.cpu.emu_start(dev_boot.syms["Reset_Handler"], main_stop, count=200000)
        require(dev_boot.cpu.reg_read(dev_boot.pc) == main_stop, f"{board} Reset_Handler did not reach main")
        require(
            bytes(dev_boot.cpu.mem_read(bss_start, bss_end - bss_start)) == b"\x00" * (bss_end - bss_start),
            f"{board} Reset_Handler failed to zero .bss",
        )

    # Case C0: zero input (Switch=0) -> safe stopped output.
    dev0 = V7Device(elf_path, board)
    dev0.set_switch(0)
    dev0.set_imu(0.0, 0.0, 0.0)
    c0_insns = dev0.call("v7_tick", count_insns=True)
    c0 = dev0.snapshot()
    require(
        c0["ccr1"] == 3600
        and c0["ccr2"] == 3600
        and c0["m1_brk"] == 0
        and c0["m2_brk"] == 0
        and c0["switch"] == 0,
        f"{board} C0 failed: {c0}",
    )

    # Case C1: normal upright control (pitch=-0.8, Gy=0, Switch=1).
    dev1 = V7Device(elf_path, board)
    dev1.set_switch(1)
    dev1.set_imu(-0.8, 0.0, 0.0)
    c1_insns = dev1.call("v7_tick", count_insns=True)
    c1 = dev1.snapshot()
    require(
        c1["zhili_out"] == -39
        and c1["sudu_out"] == 0
        and c1["zhuan_out"] == 10
        and c1["pwm_out1"] == -149
        and c1["pwm_out2"] == -169
        and c1["ccr1"] == 3451
        and c1["ccr2"] == 3431
        and c1["m1_brk"] == 1
        and c1["m2_brk"] == 1
        and c1["m1_dir"] == 1
        and c1["m2_dir"] == 0,
        f"{board} C1 divergence: expected CCR1=3451/CCR2=3431/zhili=-39, got {c1}",
    )

    # Case C2: 7-tick sequence with real hardware TIM2/TIM4 encoder counts (+10,+10) & pitch flip.
    dev2 = V7Device(elf_path, board)
    dev2.set_switch(1)
    c2_ticks: list[dict[str, int]] = []
    c2_insns: list[int] = []
    for tick in range(1, 8):
        pitch = -0.8 if tick <= 4 else -2.8
        dev2.set_imu(pitch, 0.0, 0.0)
        if tick == 4:
            dev2.set_encoders(10, 10)
        c2_insns.append(dev2.call("v7_tick", count_insns=True))
        c2_ticks.append(dev2.snapshot())
    # Tick 4 must have sampled (+10,+10) and reset hardware TIM2/TIM4 CNT back to 0.
    require(
        c2_ticks[3]["speed_1"] == 10
        and c2_ticks[3]["speed_2"] == 10
        and c2_ticks[3]["enc1_cnt"] == 0
        and c2_ticks[3]["enc2_cnt"] == 0,
        f"{board} C2 tick-4 encoder sampling failed: {c2_ticks[3]}",
    )
    # Pitch flip (-0.8 -> -2.8) must reverse motor direction outputs cleanly.
    require(
        c2_ticks[0]["m1_dir"] == 1
        and c2_ticks[0]["m2_dir"] == 0
        and c2_ticks[4]["m1_dir"] == 0
        and c2_ticks[4]["m2_dir"] == 1,
        f"{board} C2 direction flip failed: t1={c2_ticks[0]} t5={c2_ticks[4]}",
    )

    # Case C3: direct saturation boundary (documents Q2 unclamped Motor_xianfu behavior).
    dev3 = V7Device(elf_path, board)
    c3_rows: list[dict[str, int]] = []
    for pwm in C3_SATURATION_INPUTS:
        dev3.call("v7_motor_direct", pwm)
        row = {"pwm": pwm}
        row.update(dev3.motor_pins_and_ccr())
        c3_rows.append(row)
    # Q2 parity check: +/-1501 -> CCR=2099 (unclamped because Motor_xianfu return value is discarded).
    by_pwm = {row["pwm"]: row for row in c3_rows}
    require(by_pwm[1501]["ccr1"] == 2099 and by_pwm[-1501]["ccr1"] == 2099, f"{board} C3 Q2 check")

    # Case C4: hardware key press on PA2 (20ms Key_Proc debounce) toggles Switch & PC13 LED.
    dev4 = V7Device(elf_path, board)
    dev4.set_switch(0)
    dev4.set_imu(-0.8, 0.0, 0.0)
    dev4.set_key_up(False)
    dev4.call("v7_tick")
    c4_before = dev4.snapshot()
    require(c4_before["switch"] == 0 and c4_before["led_pc13"] == 0, f"{board} C4 init")

    dev4.set_key_up(True)
    for _ in range(19):
        dev4.call("v7_tick")
    c4_on = dev4.snapshot()
    require(
        c4_on["switch"] == 1
        and c4_on["led_pc13"] == 1
        and c4_on["ccr1"] == 3451
        and c4_on["ccr2"] == 3431
        and c4_on["m1_brk"] == 1,
        f"{board} C4 key-on failed: {c4_on}",
    )

    dev4.set_key_up(False)
    for _ in range(20):
        dev4.call("v7_tick")
    c4_hold = dev4.snapshot()
    require(c4_hold["switch"] == 1 and c4_hold["led_pc13"] == 1, f"{board} C4 hold failed")

    dev4.set_key_up(True)
    for _ in range(20):
        dev4.call("v7_tick")
    c4_off = dev4.snapshot()
    require(
        c4_off["switch"] == 0
        and c4_off["led_pc13"] == 0
        and c4_off["ccr1"] == 3600
        and c4_off["ccr2"] == 3600
        and c4_off["m1_brk"] == 0,
        f"{board} C4 key-off failed: {c4_off}",
    )

    # Case C5a: deterministic tilt boundary pitch=13.2 (|13.2 - (-1.8)| == 15.0, not > 15.0).
    dev5a = V7Device(elf_path, board)
    dev5a.set_switch(1)
    dev5a.set_imu(13.2, 0.0, 0.0)
    dev5a.call("v7_tick")
    c5a = dev5a.snapshot()
    require(c5a["zhili_out"] == -600 and c5a["sudu_out"] == 0, f"{board} C5a failed: {c5a}")

    # Case C5b: non-contractual Q1 UB observations at 25 deg and 85 deg (NOT asserted identical across ISAs).
    c5b_obs: dict[str, dict[str, int]] = {}
    for label, angle in (("pitch_25", 25.0), ("pitch_85", 85.0)):
        dev_ub = V7Device(elf_path, board)
        dev_ub.set_switch(1)
        dev_ub.set_imu(angle, 0.0, 0.0)
        dev_ub.call("v7_tick")
        c5b_obs[label] = dev_ub.snapshot()

    parts = dev0.migration_id.split(":")
    require(len(parts) == 5, f"malformed v7_migration_id: {dev0.migration_id}")
    source_hashes = dict(zip(V7_SOURCE_RELPATHS, parts[1:], strict=True))

    return {
        "board": board,
        "elf_sha256": sha256_file(elf_path),
        "migration_id": dev0.migration_id,
        "source_sha256": source_hashes,
        "sections": {
            "init": dev0.sections.get(".init", 0),
            "vector": dev0.sections.get(".vector", 0),
            "vectors": dev0.sections.get(".vectors", 0),
            "text": dev0.sections.get(".text", 0),
            "data": dev0.sections.get(".data", 0),
            "bss": dev0.sections.get(".bss", 0),
            "stack": dev0.sections.get(".stack", 0),
            "flash_bytes": (
                dev0.sections.get(".init", 0)
                + dev0.sections.get(".vector", 0)
                + dev0.sections.get(".vectors", 0)
                + dev0.sections.get(".text", 0)
                + dev0.sections.get(".data", 0)
            ),
            "ram_bytes": dev0.sections.get(".data", 0) + dev0.sections.get(".bss", 0),
        },
        "hw_init": dev0.hw_init,
        "instruction_counts": {
            "c0_tick_idle": c0_insns,
            "c1_tick_upright": c1_insns,
            "c2_tick_min": min(c2_insns),
            "c2_tick_max": max(c2_insns),
            "c2_tick_4_encoder": c2_insns[3],
        },
        "contract_cases": {
            "C0": c0,
            "C1": c1,
            "C2": c2_ticks,
            "C3": c3_rows,
            "C4": {
                "before": c4_before,
                "after_press_20ms": c4_on,
                "after_release_40ms": c4_hold,
                "after_second_press_60ms": c4_off,
            },
            "C5a_safe_13_2": c5a,
        },
        "q1_ub_observations": c5b_obs,
    }


def validate_record(
    record: dict[str, Any],
    elf_path: Path,
    board: str,
    run_id: str,
    expected_sources: dict[str, str] | None,
) -> None:
    require(record.get("run") == run_id, f"stale run: expected {run_id}, got {record.get('run')}")
    require(record.get("board") == board, f"wrong target: expected {board}")
    require(record.get("elf_sha256") == sha256_file(elf_path), "wrong artifact")
    if expected_sources is not None:
        require(
            record.get("source_sha256") == expected_sources,
            "business source does not match expected SHA-256",
        )


def load_expected_sources(
    src_dir: Path | None, frozen_measurements: Path | None
) -> dict[str, str] | None:
    if src_dir is not None:
        return {rel: sha256_file(src_dir / rel) for rel in V7_SOURCE_RELPATHS}
    if frozen_measurements is not None and frozen_measurements.is_file():
        data = json.loads(frozen_measurements.read_text(encoding="utf-8"))
        sources = data.get("inputs", {}).get("source_sha256")
        if isinstance(sources, dict):
            return {str(k): str(v) for k, v in sources.items()}
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path, help="Build directory containing per-board subdirs")
    parser.add_argument("run", help="Run identifier bound into evidence JSON")
    parser.add_argument("boards", nargs="+", choices=tuple(TARGETS))
    parser.add_argument(
        "--src-dir",
        type=Path,
        default=None,
        help="Optional extracted V7 source directory for source SHA-256 verification",
    )
    parser.add_argument(
        "--measurements",
        type=Path,
        default=Path(__file__).with_name("measurements.json"),
        help="Path to frozen measurements.json reference",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate existing per-board replay JSON records without overwriting them",
    )
    parser.add_argument(
        "--write-measurements",
        type=Path,
        default=None,
        help="Write aggregated desanitized measurements JSON to this path",
    )
    args = parser.parse_args()

    frozen_path = args.measurements if args.measurements.is_file() else None
    frozen_data = json.loads(frozen_path.read_text(encoding="utf-8")) if frozen_path else None
    expected_sources = load_expected_sources(args.src_dir, frozen_path)

    baseline_contract: dict[str, Any] | None = None
    all_results: dict[str, dict[str, Any]] = {}

    for board in args.boards:
        elf_path = resolve_elf_path(args.build, board)
        report_path = elf_path.with_suffix(".json")
        if args.check:
            require(report_path.is_file(), f"missing saved replay report for {board}")
            previous = json.loads(report_path.read_text(encoding="utf-8"))
            validate_record(previous, elf_path, board, args.run, expected_sources)
        else:
            previous = None

        evidence = run_board_suite(elf_path, board)
        evidence["run"] = args.run

        # Verify source hashes AFTER behavioral replay so mutated-source counterexamples report
        # exact physical divergence first, while still catching unmutated-output tampering.
        if expected_sources is not None:
            require(
                evidence["source_sha256"] == expected_sources,
                f"{board}: business source does not match expected SHA-256",
            )
        if frozen_data is not None and not args.write_measurements:
            frozen_contract = frozen_data.get("contract_cases")
            if frozen_contract is not None:
                require(
                    evidence["contract_cases"] == frozen_contract,
                    f"{board}: contract cases diverge from frozen measurements.json",
                )

        if baseline_contract is None:
            baseline_contract = evidence["contract_cases"]
        else:
            require(
                evidence["contract_cases"] == baseline_contract,
                f"{board}: contract cases diverge from baseline board",
            )

        if args.check:
            require(previous == evidence, f"{board}: replay mismatch against saved record")
        else:
            report_path.write_text(
                json.dumps(evidence, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
            )

        all_results[board] = evidence
        ic = evidence["instruction_counts"]
        print(
            f"v7_hal_{board} {evidence['elf_sha256'][:16]} "
            f"C0..C5a MATCH (C1={ic['c1_tick_upright']} insns, C2_enc={ic['c2_tick_4_encoder']} insns)"
        )

    if args.write_measurements is not None:
        first_board = args.boards[0]
        summary = {
            "schema_version": 1,
            "run": args.run,
            "verification_level": "L1+L2 offline (Unicorn MMIO replay; L3/L4 hardware NOT_RUN)",
            "inputs": {
                "source_sha256": all_results[first_board]["source_sha256"],
                "c3_saturation_inputs": list(C3_SATURATION_INPUTS),
            },
            "contract_cases": baseline_contract,
            "targets": {
                board: {
                    "elf_sha256": res["elf_sha256"],
                    "sections": res["sections"],
                    "hw_init": res["hw_init"],
                    "instruction_counts": res["instruction_counts"],
                    "q1_ub_observations": res["q1_ub_observations"],
                }
                for board, res in all_results.items()
            },
            "known_source_defects": {
                "Q1": "Sudu_PID() returns without value when |pitch - (-1.8)| > 15 deg (C UB), caller overwrites motor PWM, and >=80 deg branch is unreachable while Switch!=0.",
                "Q2": "Motor_xianfu(PWM) return value is discarded in Motor1_SetPWM/Motor2_SetPWM (+/-1501 -> CCR=2099, unclamped; independent_spec=FAIL).",
                "Q3": "Zhuan_PID() returns set_turn (10) instead of computed pwm_zhuan.",
                "dead_code": "Lib/Src/zyf_pid.c:PID_Update is unreferenced and removed by --gc-sections on all three targets (matches original STM32 .map).",
            },
        }
        args.write_measurements.parent.mkdir(parents=True, exist_ok=True)
        args.write_measurements.write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"Wrote {args.write_measurements}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
