cmake_minimum_required(VERSION 3.21)

project(schfirm_dock_v2_f103 C ASM)

set(CMAKE_C_STANDARD 11)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

# Locate official STM32Cube F1 CMSIS headers & startup without vendoring ST blobs in repo
set(STM32CUBE_F1_DIR "" CACHE PATH "Path to official STM32Cube_FW_F1_V1.8.x repository")
if(NOT STM32CUBE_F1_DIR)
    if(DEFINED ENV{STM32CUBE_F1_DIR} AND EXISTS "$ENV{STM32CUBE_F1_DIR}")
        set(STM32CUBE_F1_DIR "$ENV{STM32CUBE_F1_DIR}")
    else()
        set(_home "$ENV{USERPROFILE}")
        if(NOT _home)
            set(_home "$ENV{HOME}")
        endif()
        file(TO_CMAKE_PATH "${_home}" _home)
        foreach(_cand
            "${_home}/STM32Cube/Repository/STM32Cube_FW_F1_V1.8.7"
            "${_home}/STM32Cube/Repository/STM32Cube_FW_F1_V1.8.6"
        )
            if(EXISTS "${_cand}/Drivers/CMSIS/Device/ST/STM32F1xx/Include/stm32f103xb.h")
                set(STM32CUBE_F1_DIR "${_cand}")
                break()
            endif()
        endforeach()
    endif()
endif()

if(NOT EXISTS "${STM32CUBE_F1_DIR}/Drivers/CMSIS/Device/ST/STM32F1xx/Include/stm32f103xb.h")
    message(FATAL_ERROR "STM32Cube F1 CMSIS package not found. Pass -DSTM32CUBE_F1_DIR=<path>.")
endif()
file(TO_CMAKE_PATH "${STM32CUBE_F1_DIR}" STM32CUBE_F1_DIR)
message(STATUS "Using official STM32Cube F1 CMSIS: ${STM32CUBE_F1_DIR}")

set(CMSIS_INC "${STM32CUBE_F1_DIR}/Drivers/CMSIS/Include")
set(CMSIS_DEV_INC "${STM32CUBE_F1_DIR}/Drivers/CMSIS/Device/ST/STM32F1xx/Include")
set(STARTUP_ASM "${STM32CUBE_F1_DIR}/Drivers/CMSIS/Device/ST/STM32F1xx/Source/Templates/gcc/startup_stm32f103xb.s")
set(SYSTEM_C "${STM32CUBE_F1_DIR}/Drivers/CMSIS/Device/ST/STM32F1xx/Source/Templates/system_stm32f1xx.c")
set(LINKER_SCRIPT "${CMAKE_CURRENT_SOURCE_DIR}/linker/STM32F103C8Tx_FLASH.ld")

set(COMMON_CPU_FLAGS
    -mcpu=cortex-m3
    -mthumb
    -mfloat-abi=soft
    -ffunction-sections
    -fdata-sections
)

# Third-party ST CMSIS system file kept in its own library with upstream warning policy
add_library(stm32f1_cmsis STATIC
    "${SYSTEM_C}"
    "${STARTUP_ASM}"
)
target_include_directories(stm32f1_cmsis PUBLIC
    "${CMSIS_INC}"
    "${CMSIS_DEV_INC}"
)
target_compile_definitions(stm32f1_cmsis PUBLIC STM32F103xB)
target_compile_options(stm32f1_cmsis PRIVATE
    ${COMMON_CPU_FLAGS}
    -Wall
)

# First-party SchFirm Dock V2 firmware compiled with strict -Wall -Wextra -Werror
add_executable(${PROJECT_NAME}.elf
    src/main.c
    src/bsp_dock_v2.c
    src/drv_uart1.c
    src/drv_spi_w25q64.c
    src/drv_i2c_sht30.c
    src/drv_pwm_adc_dma.c
    src/drv_can1.c
    src/app_selftest.c
    src/syscalls_minimal.c
)

target_include_directories(${PROJECT_NAME}.elf PRIVATE
    "${CMAKE_CURRENT_SOURCE_DIR}/inc"
)
target_link_libraries(${PROJECT_NAME}.elf PRIVATE stm32f1_cmsis)

target_compile_options(${PROJECT_NAME}.elf PRIVATE
    ${COMMON_CPU_FLAGS}
    -Wall
    -Wextra
    -Werror
    -Wshadow
    -Wstrict-prototypes
    -fstack-usage
    -Og
    -g3
)

target_link_options(${PROJECT_NAME}.elf PRIVATE
    ${COMMON_CPU_FLAGS}
    -T "${LINKER_SCRIPT}"
    -Wl,-Map=${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}.map,--cref
    -Wl,--gc-sections
    -Wl,--print-memory-usage
    --specs=nano.specs
)

set_target_properties(${PROJECT_NAME}.elf PROPERTIES
    LINK_DEPENDS "${LINKER_SCRIPT}"
)

add_custom_command(TARGET ${PROJECT_NAME}.elf POST_BUILD
    COMMAND ${CMAKE_OBJCOPY} -O ihex $<TARGET_FILE:${PROJECT_NAME}.elf> ${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}.hex
    COMMAND ${CMAKE_OBJCOPY} -O binary $<TARGET_FILE:${PROJECT_NAME}.elf> ${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}.bin
    COMMAND ${CMAKE_SIZE} --format=berkeley $<TARGET_FILE:${PROJECT_NAME}.elf>
    COMMENT "Generating HEX/BIN and reporting ELF static size"
)
