ENTRY(Reset_Handler)
MEMORY {
    FLASH (rx) : ORIGIN = 0x08000000, LENGTH = rom_bytes
    RAM (rw) : ORIGIN = 0x20000000, LENGTH = ram_bytes
}
_stack = ORIGIN(RAM) + LENGTH(RAM);
SECTIONS {
    .vectors : { KEEP(*(.vectors)) } > FLASH
    .text : { *(.text*) *(.rodata*) . = ALIGN(4); } > FLASH
    .ARM.exidx : { *(.ARM.exidx*) } > FLASH
    .data : {
        _data = .; *(.data*) . = ALIGN(4); _edata = .;
    } > RAM AT> FLASH
    _load = LOADADDR(.data);
    .bss (NOLOAD) : {
        _bss = .; *(.bss*) *(COMMON) . = ALIGN(4); _end = .;
    } > RAM
    ASSERT(_end + 2048 <= _stack, "less than 2 KiB stack space")
}
