set(PORT "${ROOT}/ports/${BOARD}")
set(SDK "$ENV{MIG_SDK}" CACHE PATH "Extracted device directory or WCH EVT/EXAM")
set(CORE "$ENV{MIG_CORE}" CACHE PATH "CMSIS Core Include for Arm")
if(NOT SDK OR (NOT BOARD STREQUAL "ch32v203" AND NOT CORE))
    message(FATAL_ERROR "Set MIG_SDK and (for Arm) MIG_CORE before configuring")
endif()
set(LINKER "${ROOT}/arm.ld")
set(STARTUP "${ROOT}/arm.c")
set(INCLUDES "${PORT}")
include("${PORT}/sdk.cmake")
set(BUSINESS "${CMAKE_CURRENT_SOURCE_DIR}/../app.c")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${BUSINESS}")
file(SHA256 "${BUSINESS}" APP_HASH)
set_source_files_properties("${ROOT}/platform.c" PROPERTIES
    COMPILE_DEFINITIONS "MIGRATION_ID=\"${PROJECT_NAME}:${APP_HASH}\"")
add_executable(image "${ROOT}/platform.c" "${CMAKE_CURRENT_SOURCE_DIR}/../app.c"
    "${PORT}/board.c" ${STARTUP} ${VENDOR})
target_include_directories(image PRIVATE "${ROOT}" ${INCLUDES})
target_compile_definitions(image PRIVATE APP=${APP} ${DEFINES})
target_compile_options(image PRIVATE ${CPU} -Os -ffunction-sections -fdata-sections
    "$<$<COMPILE_LANGUAGE:C>:-std=gnu11;-Wall;-Wextra>")
set_source_files_properties("${ROOT}/platform.c" "${CMAKE_CURRENT_SOURCE_DIR}/../app.c"
    "${PORT}/board.c" PROPERTIES COMPILE_OPTIONS -Werror)
set_target_properties(image PROPERTIES OUTPUT_NAME "${PROJECT_NAME}" SUFFIX ".elf"
    LINK_DEPENDS "${LINKER}")
target_link_options(image PRIVATE ${CPU} -nostdlib -Wl,--gc-sections,-u,migration_id
    "-Wl,-Map=${PROJECT_NAME}.map" ${LAYOUT} "-T${LINKER}")
if(BOARD STREQUAL "ch32v203")
    # xPack 15 ships rv32imc/ilp32, but no rv32imac_zicsr multilib.
    target_link_options(image PRIVATE -march=rv32imc)
    target_link_libraries(image PRIVATE c gcc)
else()
    target_link_libraries(image PRIVATE gcc)
endif()
add_custom_command(TARGET image POST_BUILD
    COMMAND ${SIZE} $<TARGET_FILE:image>
    COMMAND ${COPY} -O binary $<TARGET_FILE:image> ${PROJECT_NAME}.bin VERBATIM)
