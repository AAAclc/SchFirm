#include "app_selftest.h"
#include "bsp_dock_v2.h"
#include "drv_uart1.h"

int main(void)
{
    bsp_clock_info_t clk = {0U, 0U, 0U, 0U, false, false};
    bsp_init(&clk);
    drv_uart1_init(clk.apb2_hz, 115200UL);

    /* Default safe policy: Flash writes and I2C fault injection remain OFF unless explicitly authorized */
    const selftest_options_t opts = {
        .allow_flash_sector_write = false,
        .flash_test_sector_confirmed = false,
        .flash_test_sector_addr = 0U,
        .run_i2c_fault_injection = false
    };
    selftest_summary_t summary;
    app_selftest_run(&clk, &opts, &summary);
    (void)summary;

    for (;;) {
        bsp_delay_ms(500U);
    }
}
