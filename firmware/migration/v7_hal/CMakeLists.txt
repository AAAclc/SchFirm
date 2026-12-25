cmake_minimum_required(VERSION 3.21)

set(BOARD "f103" CACHE STRING "Target MCU board: f103, ch32v203, or gd32f303")
set(V7_SRC_DIR "" CACHE PATH "Path to extracted authorized PID_Project_Balance_Car source root")
set(SDK "$ENV{MIG_SDK}" CACHE PATH "Vendor SDK root (CMSIS Device / WCH EVT / GD32 DFP)")
set(CORE "$ENV{MIG_CORE}" CACHE PATH "CMSIS Core Include directory for Arm targets")

set(MIG_ROOT "${CMAKE_CURRENT_LIST_DIR}/..")
include("${MIG_ROOT}/compiler.cmake")
project(v7_hal_${BOARD} C ASM)

if(NOT V7_SRC_DIR OR NOT EXISTS "${V7_SRC_DIR}/APP/Src/task_main.c")
    message(FATAL_ERROR "Set -DV7_SRC_DIR=<extracted PID_Project_Balance_Car directory>")
endif()
if(NOT SDK)
    message(FATAL_ERROR "Set MIG_SDK or -DSDK=<vendor SDK path>")
endif()
if(NOT BOARD STREQUAL "ch32v203" AND NOT CORE)
    message(FATAL_ERROR "Set MIG_CORE or -DCORE=<CMSIS Include path> for Arm targets")
endif()

set(PORT_DIR "${CMAKE_CURRENT_LIST_DIR}/ports/${BOARD}")
if(NOT EXISTS "${PORT_DIR}/port.cmake")
    message(FATAL_ERROR "Unsupported BOARD=${BOARD}; expected f103, ch32v203, or gd32f303")
endif()

set(LINKER "${MIG_ROOT}/arm.ld")
set(STARTUP "${CMAKE_CURRENT_LIST_DIR}/arm_v7.c")
set(INCLUDES "${CMAKE_CURRENT_LIST_DIR}" "${PORT_DIR}")
set(VENDOR "")
set(DEFINES "")
set(LAYOUT "")
include("${PORT_DIR}/port.cmake")

set(V7_BUSINESS_SOURCES
    "${V7_SRC_DIR}/APP/Src/task_main.c"
    "${V7_SRC_DIR}/Lib/Src/Motor.c"
    "${V7_SRC_DIR}/Lib/Src/Encoder.c"
    "${V7_SRC_DIR}/Lib/Src/zyf_key.c"
    "${V7_SRC_DIR}/Lib/Src/zyf_pid.c"
)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${V7_BUSINESS_SOURCES})

file(SHA256 "${V7_SRC_DIR}/APP/Src/task_main.c" SHA_TASK_MAIN)
file(SHA256 "${V7_SRC_DIR}/Lib/Src/Motor.c" SHA_MOTOR)
file(SHA256 "${V7_SRC_DIR}/Lib/Src/Encoder.c" SHA_ENCODER)
file(SHA256 "${V7_SRC_DIR}/Lib/Src/zyf_key.c" SHA_KEY)

set_source_files_properties("${CMAKE_CURRENT_LIST_DIR}/v7_platform.c" PROPERTIES
    COMPILE_DEFINITIONS "V7_MIGRATION_ID=\"v7_hal_${BOARD}:${SHA_TASK_MAIN}:${SHA_MOTOR}:${SHA_ENCODER}:${SHA_KEY}\"")

add_executable(image
    "${CMAKE_CURRENT_LIST_DIR}/v7_platform.c"
    "${PORT_DIR}/port_${BOARD}.c"
    ${STARTUP}
    ${VENDOR}
    ${V7_BUSINESS_SOURCES}
)

# Bridge headers override STM32 HAL/Core includes so unmodified V7 control sources bind to native target SDKs.
target_include_directories(image PRIVATE
    "${CMAKE_CURRENT_LIST_DIR}/hal_bridge"
    "${V7_SRC_DIR}/APP/Inc"
    "${V7_SRC_DIR}/Lib/Inc"
    ${INCLUDES}
)
target_compile_definitions(image PRIVATE ${DEFINES})
target_compile_options(image PRIVATE ${CPU} -O2 -ffunction-sections -fdata-sections
    "$<$<COMPILE_LANGUAGE:C>:-std=gnu11;-fno-tree-loop-distribute-patterns;-Wall;-Wextra>")

# Enforce -Werror strictly on our own adaptation/startup sources; preserve unmodified upstream V7 diagnostics.
set_source_files_properties(
    "${CMAKE_CURRENT_LIST_DIR}/v7_platform.c"
    "${PORT_DIR}/port_${BOARD}.c"
    PROPERTIES COMPILE_OPTIONS "-Werror"
)
if(NOT BOARD STREQUAL "ch32v203")
    set_source_files_properties("${STARTUP}" PROPERTIES COMPILE_OPTIONS "-Werror")
endif()
if(CMAKE_C_COMPILER_VERSION VERSION_GREATER_EQUAL "14.0")
    # Unmodified upstream task_main.c has pre-GCC14 implicit OLED_Proc() and Q1 valueless return in Sudu_PID().
    set_source_files_properties("${V7_SRC_DIR}/APP/Src/task_main.c" PROPERTIES
        COMPILE_OPTIONS "-Wno-error=implicit-function-declaration;-Wno-error=return-mismatch")
endif()

set_target_properties(image PROPERTIES
    OUTPUT_NAME "${PROJECT_NAME}"
    SUFFIX ".elf"
    LINK_DEPENDS "${LINKER}"
)
target_link_options(image PRIVATE
    ${CPU} -nostdlib
    -Wl,--gc-sections,-u,v7_migration_id,-u,v7_mm_offsets,-u,v7_configure,-u,v7_reset_state,-u,v7_tick,-u,v7_motor_direct
    "-Wl,-Map=${PROJECT_NAME}.map"
    ${LAYOUT} "-T${LINKER}"
)
if(BOARD STREQUAL "ch32v203")
    # xPack 15 ships rv32imc/ilp32 multilib (binary-compatible with rv32imac_zicsr).
    # Stage libgcc.a in the build directory using CMake's Unicode file API so linking succeeds
    # even if the toolchain itself sits under a non-ASCII path on Windows.
    get_filename_component(RISCV_BIN_DIR "${CMAKE_C_COMPILER}" DIRECTORY)
    get_filename_component(RISCV_ROOT_DIR "${RISCV_BIN_DIR}" DIRECTORY)
    file(GLOB RISCV_LIBGCC_CANDIDATES "${RISCV_ROOT_DIR}/lib/gcc/riscv-none-elf/*/rv32imc/ilp32/libgcc.a")
    if(RISCV_LIBGCC_CANDIDATES)
        list(GET RISCV_LIBGCC_CANDIDATES 0 RISCV_LIBGCC)
        file(COPY_FILE "${RISCV_LIBGCC}" "${CMAKE_CURRENT_BINARY_DIR}/libgcc_rv32imc.a")
        target_link_libraries(image PRIVATE "${CMAKE_CURRENT_BINARY_DIR}/libgcc_rv32imc.a")
    else()
        target_link_options(image PRIVATE -march=rv32imc)
        target_link_libraries(image PRIVATE gcc)
    endif()
else()
    target_link_libraries(image PRIVATE gcc)
endif()

add_custom_command(TARGET image POST_BUILD
    COMMAND ${SIZE} $<TARGET_FILE:image>
    COMMAND ${COPY} -O binary $<TARGET_FILE:image> ${PROJECT_NAME}.bin VERBATIM
)
