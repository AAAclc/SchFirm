set(DEFINES STM32F103xB V7_BOARD_F103)
set(LAYOUT -Wl,--defsym,rom_bytes=65536 -Wl,--defsym,ram_bytes=20480)
list(APPEND INCLUDES "${SDK}" "${CORE}")
