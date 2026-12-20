/* Host only. Reuse M2 register doubles, intercept two observations, and
 * call the real boot path without modifying the firmware or M2 fixtures. */
#if !defined(SCHFIRM_HOST_TEST) || defined(NDEBUG)
#error "Requires the host register doubles and enabled assertions"
#endif
#include <stdlib.h>

#define main run_m2_checks
#define mock_uart1_on_tx store_uart_byte
#define mock_adc_dma_on_start fill_dma
#define mock_i2c_on_wait_flag respond_to_flag
#include "test_dock_v2_host.c"
#undef mock_i2c_on_wait_flag
#undef mock_adc_dma_on_start
#undef mock_uart1_on_tx
#undef main

static FILE *events;
static const uint32_t apb1 = 36000000U;

void bsp_init(bsp_clock_info_t *clk)
{
    *clk = (bsp_clock_info_t){72000000U, 72000000U, apb1, 72000000U, true, true};
}

void mock_uart1_on_tx(uint8_t byte)
{
    store_uart_byte(byte);
    if (events != NULL) {
        assert(fprintf(events, "%u,%u\n", (unsigned)g_now_ms, (unsigned)byte) > 0);
    }
}

void mock_adc_dma_on_start(volatile uint16_t *buf, uint32_t n, uint16_t ccr)
{
    fill_dma(buf, n, ccr);
    if (events == NULL) {
        return;
    }
    static const uint16_t expected[] = {1023U, 2047U, 3071U};
    unsigned step = g_adc.dma_start_count - 1U;
    assert(step < 3U && ccr == (step + 1U) * 250U);
    assert(TIM3->PSC == 6U && TIM3->ARR == 999U);
    assert(ADC1->SQR3 == (1U << ADC_SQR3_SQ2_Pos));
    assert(n == 16U && DMA1_Channel1->CNDTR == 32U);
    assert((DMA1->ISR & DMA_ISR_TCIF1) != 0U);
    for (uint32_t k = 0; k < n; k++) {
        assert(buf[k * 2U] == 2048U && buf[k * 2U + 1U] == expected[step]);
    }
    printf("DMA CCR=%u pairs=%u PA0=%u PA1=%u\n",
           (unsigned)ccr, (unsigned)n, (unsigned)buf[0], (unsigned)buf[1]);
}

static bool stall_rx;

void mock_i2c_on_wait_flag(uint32_t flag)
{
    if (stall_rx && g_i2c.frame_cursor == 3U && flag == I2C_SR1_RXNE) {
        return; /* The driver's clock can still advance while polling. */
    }
    respond_to_flag(flag);
}

static void check_recovery(const char *name, i2c_status_t status,
                           unsigned clocks, unsigned frames)
{
    i2c_recovery_verify_t v;
    uint32_t start = g_now_ms;
    i2c_status_t actual = drv_i2c1_verify_recovery(apb1, 3U, 50U, 300U, &v);
    printf("I2C %s status=%u clocks=%u frames=%u mock_ms=%u\n", name, (unsigned)actual,
           (unsigned)v.bus_recovery.clocks_sent, (unsigned)v.valid_consecutive_frames,
           (unsigned)(g_now_ms - start));
    assert(actual == status && v.bus_recovery.clocks_sent == clocks);
    assert(v.valid_consecutive_frames == frames);
    bool released = status != I2C_ERR_BUS_STUCK;
    assert(v.bus_recovery.sda_released == released && v.bus_recovery.stop_sent == released);
    if (status == I2C_OK) {
        assert(v.bus_recovery.bus_idle_after_reinit && g_now_ms - start <= 300U);
        assert(v.last_reading.temp_centi_c == 2500 && v.last_reading.rh_centi_pct == 5000U);
    }
}

static void replay_i2c(void)
{
    reset_all_mocks();
    /* Fixed wire vector avoids using the driver as its own CRC oracle. */
    static const uint8_t frame[] = {0x66U, 0x66U, 0x93U, 0x80U, 0x00U, 0xA2U};
    for (unsigned i = 0; i < 3; i++) {
        memcpy(g_i2c.frame_queue[i], frame, sizeof(frame));
    }
    check_recovery("idle", I2C_OK, 0, 3);

    reset_all_mocks();
    GPIOB->IDR &= ~GPIO_IDR_IDR7;
    I2C1->SR2 |= I2C_SR2_BUSY; /* M2 double frees SDA on the third pulse. */
    check_recovery("transient", I2C_OK, 3, 3);

    reset_all_mocks();
    bsp_i2c_fault_inject_assert();
    check_recovery("held", I2C_ERR_BUS_STUCK, 9, 0);
    assert(g_i2c.frame_cursor == 0U);
    bsp_i2c_fault_inject_release(); /* Retain the same bus and sensor state. */
    check_recovery("released", I2C_OK, 0, 3);
    assert(g_i2c.frame_cursor == 3U);

    reset_all_mocks();
    g_i2c.frame_queue[1][5] ^= 1U;
    check_recovery("second-crc", I2C_ERR_CRC, 0, 1);
    reset_all_mocks();
    stall_rx = true;
    check_recovery("poll-timeout", I2C_ERR_TIMEOUT, 0, 2);
    assert(g_now_ms <= 300U);
    stall_rx = false;
    reset_all_mocks();
    g_i2c.frame_extra_delay_ms[2] = 240U;
    check_recovery("third-stall", I2C_ERR_TIMEOUT, 0, 2);
}

static void observe_idle(uint32_t ms)
{
    static unsigned loops;
    static uint32_t idle;
    assert(ms == 500U);
    if (loops == 0U) {
        idle = g_now_ms;
    }
    bsp_delay_ms(ms);
    if (++loops == 2U) {
        assert(USART1->BRR == 625U && g_adc.dma_start_count == 3U);
        assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);
        assert((CAN1->BTR & (CAN_BTR_LBKM | CAN_BTR_SILM)) == (CAN_BTR_LBKM | CAN_BTR_SILM));
        assert(fprintf(events, "%u,%u\n", (unsigned)idle, (unsigned)g_now_ms) > 0);
        assert(fclose(events) == 0);
        exit(0);
    }
}

/* Only intercept main's idle delays. Driver delays still advance the M2 clock. */
#define main dock_main
#define bsp_delay_ms observe_idle
#include "main.c"
#undef bsp_delay_ms
#undef main

int main(int argc, char **argv)
{
    assert(argc == 2);
    assert(run_m2_checks() == 0);
    replay_i2c();
    /* Use the M2 sector emulator only. The boot below keeps both options off. */
    reset_all_mocks();
    const selftest_options_t all = {true, true, W25Q64_AUTHORIZED_TEST_SECTOR_ADDR, true};
    selftest_summary_t result;
    bsp_clock_info_t clk;
    bsp_init(&clk);
    app_selftest_run(&clk, &all, &result);
    assert(result.overall == ST_PASS);
    assert(strstr(g_uart_log, "FLASH_RW crc_w=0xDDF51AD0 crc_r=0xDDF51AD0 st=0 PASS"));
    assert(strstr(g_uart_log, "Overall=PASS executed=6/6 blocked=0 skipped=0"));
    puts("Host doubles only: 6/6 CRC32=DDF51AD0");
    reset_all_mocks();
    g_adc.hang_dma = true;
    pwm_adc_report_t report;
    assert(drv_pwm_adc_dma_init(apb1, 20U) == LOOPBACK_OK);
    assert(drv_pwm_adc_dma_run_steps(&report, 50U) == LOOPBACK_ERR_TIMEOUT);
    assert(g_adc.dma_start_count == 1U && DMA1_Channel1->CCR == 0U);

    reset_all_mocks();
    events = fopen("events.csv", "wb");
    assert(events != NULL);
    assert(fprintf(events, "DockV2-F103,%s,mock-ms,J_UART1.3-TX\n", argv[1]) > 0);
    dock_main();
    return 1; /* A normal boot must enter the idle loop. */
}
