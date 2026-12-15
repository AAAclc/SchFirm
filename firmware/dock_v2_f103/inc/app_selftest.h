#ifndef APP_SELFTEST_H
#define APP_SELFTEST_H

#include <stdbool.h>
#include <stdint.h>
#include "bsp_dock_v2.h"

typedef enum {
    ST_PASS = 0,
    ST_FAIL = 1,
    ST_BLOCKED = 2,
    ST_SKIPPED = 3
} selftest_item_status_t;

typedef struct {
    bool allow_flash_sector_write;
    bool flash_test_sector_confirmed;
    uint32_t flash_test_sector_addr;
    bool run_i2c_fault_injection;
} selftest_options_t;

typedef struct {
    selftest_item_status_t flash_id;
    selftest_item_status_t flash_rw;
    selftest_item_status_t sht30_read;
    selftest_item_status_t i2c_fault_recovery;
    selftest_item_status_t pwm_adc_dma;
    selftest_item_status_t can1_loopback;
    selftest_item_status_t overall;
} selftest_summary_t;

void app_selftest_run(
    const bsp_clock_info_t *clk,
    const selftest_options_t *opts,
    selftest_summary_t *out_summary
);

#endif /* APP_SELFTEST_H */
