#include <stddef.h>
#include "app_selftest.h"
#include "drv_can1.h"
#include "drv_i2c_sht30.h"
#include "drv_pwm_adc_dma.h"
#include "drv_spi_w25q64.h"
#include "drv_uart1.h"

static selftest_item_status_t compute_overall(const selftest_summary_t *s)
{
    const selftest_item_status_t items[6] = {
        s->flash_id,
        s->flash_rw,
        s->sht30_read,
        s->i2c_fault_recovery,
        s->pwm_adc_dma,
        s->can1_loopback
    };
    bool has_blocked = false;
    for (size_t i = 0U; i < 6U; i++) {
        if (items[i] == ST_FAIL) {
            return ST_FAIL;
        }
        if (items[i] == ST_BLOCKED) {
            has_blocked = true;
        }
    }
    return has_blocked ? ST_BLOCKED : ST_PASS;
}

void app_selftest_run(
    const bsp_clock_info_t *clk,
    const selftest_options_t *opts,
    selftest_summary_t *out_summary
)
{
    selftest_summary_t summary = {
        .flash_id = ST_SKIPPED,
        .flash_rw = ST_SKIPPED,
        .sht30_read = ST_SKIPPED,
        .i2c_fault_recovery = ST_SKIPPED,
        .pwm_adc_dma = ST_SKIPPED,
        .can1_loopback = ST_SKIPPED,
        .overall = ST_FAIL
    };

    (void)drv_uart1_write_str("\r\n[SCHFIRM] DockV2 STM32F103C8T6 SelfTest Start\r\n", 20U);
    (void)drv_uart1_write_str("CLK sys=", 20U);
    drv_uart1_write_u32_dec(clk->sysclk_hz);
    (void)drv_uart1_write_str(" apb1=", 20U);
    drv_uart1_write_u32_dec(clk->apb1_hz);
    (void)drv_uart1_write_str(clk->hse_active ? " HSE_PLL" : " HSI_FALLBACK", 20U);
    (void)drv_uart1_write_str(clk->clock_verified ? " VERIFIED\r\n" : " UNVERIFIED\r\n", 20U);

    /* 1. W25Q64 JEDEC ID + P0-4a gated authorized test sector CRC32 */
    drv_w25q64_init();
    w25q64_jedec_t jedec = {0U, 0U, 0U};
    flash_status_t fst = drv_w25q64_read_jedec(&jedec, 50U);
    summary.flash_id = (fst == FLASH_OK) ? ST_PASS : ST_FAIL;
    (void)drv_uart1_write_str("FLASH jedec=0x", 20U);
    drv_uart1_write_u32_hex(jedec.mfr_id, 2U);
    drv_uart1_write_u32_hex(jedec.mem_type, 2U);
    drv_uart1_write_u32_hex(jedec.capacity, 2U);
    (void)drv_uart1_write_str(" st=", 20U);
    drv_uart1_write_u32_dec((uint32_t)fst);
    (void)drv_uart1_write_str((fst == FLASH_OK) ? " PASS\r\n" : " FAIL\r\n", 20U);

    if (!opts->allow_flash_sector_write) {
        summary.flash_rw = ST_SKIPPED;
        (void)drv_uart1_write_str("FLASH_RW SKIPPED (write not authorized)\r\n", 20U);
    } else if (fst != FLASH_OK) {
        summary.flash_rw = ST_BLOCKED;
        (void)drv_uart1_write_str("FLASH_RW BLOCKED (JEDEC identity not verified)\r\n", 20U);
    } else if ((!opts->flash_test_sector_confirmed) ||
               (opts->flash_test_sector_addr != W25Q64_AUTHORIZED_TEST_SECTOR_ADDR)) {
        summary.flash_rw = ST_BLOCKED;
        (void)drv_uart1_write_str("FLASH_RW BLOCKED (test sector range unconfirmed)\r\n", 20U);
    } else {
        const w25q64_write_guard_t guard = {
            .allow_flash_write = true,
            .jedec_verified = true,
            .sector_range_confirmed = true,
            .sector_addr = opts->flash_test_sector_addr
        };
        uint32_t crc_w = 0U;
        uint32_t crc_r = 0U;
        flash_status_t wst = drv_w25q64_test_authorized_sector(&guard, &crc_w, &crc_r);
        summary.flash_rw = (wst == FLASH_OK) ? ST_PASS : ST_FAIL;
        (void)drv_uart1_write_str("FLASH_RW crc_w=0x", 20U);
        drv_uart1_write_u32_hex(crc_w, 8U);
        (void)drv_uart1_write_str(" crc_r=0x", 20U);
        drv_uart1_write_u32_hex(crc_r, 8U);
        (void)drv_uart1_write_str(" st=", 20U);
        drv_uart1_write_u32_dec((uint32_t)wst);
        (void)drv_uart1_write_str((wst == FLASH_OK) ? " PASS\r\n" : " FAIL\r\n", 20U);
    }

    /* 2. I2C1 SHT30 CRC-8 + range read + P0-4b recovery verified by 3 consecutive valid frames */
    drv_i2c1_init(clk->apb1_hz);
    sht30_reading_t reading = {0, 0U, 0U, 0U};
    i2c_status_t ist = drv_sht30_read_single(clk->apb1_hz, &reading, 50U);
    summary.sht30_read = (ist == I2C_OK) ? ST_PASS : ST_FAIL;
    (void)drv_uart1_write_str("SHT30 status=", 20U);
    drv_uart1_write_u32_dec((uint32_t)ist);
    if (ist == I2C_OK) {
        (void)drv_uart1_write_str(" temp_c100=", 20U);
        drv_uart1_write_i32_dec(reading.temp_centi_c);
        (void)drv_uart1_write_str(" rh_c100=", 20U);
        drv_uart1_write_u32_dec(reading.rh_centi_pct);
        (void)drv_uart1_write_str(" PASS\r\n", 20U);
    } else {
        (void)drv_uart1_write_str(" FAIL\r\n", 20U);
    }

    if (opts->run_i2c_fault_injection) {
        bsp_i2c_fault_inject_assert();
        bsp_delay_ms(5U);
        i2c_recovery_info_t held = {0U, false, false, false};
        i2c_status_t st_held = drv_i2c1_recover_bus(clk->apb1_hz, &held);

        bsp_i2c_fault_inject_release();
        bsp_delay_ms(5U);
        i2c_recovery_verify_t rel_ver;
        i2c_status_t st_rel = drv_i2c1_verify_recovery(
            clk->apb1_hz,
            I2C_RECOVERY_CONSECUTIVE_GOAL,
            50U,
            300U,
            &rel_ver
        );

        bool fault_ok = (st_held == I2C_ERR_BUS_STUCK) &&
                        (st_rel == I2C_OK) &&
                        (rel_ver.valid_consecutive_frames == I2C_RECOVERY_CONSECUTIVE_GOAL);
        summary.i2c_fault_recovery = fault_ok ? ST_PASS : ST_FAIL;

        (void)drv_uart1_write_str("I2C_FAULT held_st=", 20U);
        drv_uart1_write_u32_dec((uint32_t)st_held);
        (void)drv_uart1_write_str(" rel_st=", 20U);
        drv_uart1_write_u32_dec((uint32_t)st_rel);
        (void)drv_uart1_write_str(" valid_frames=", 20U);
        drv_uart1_write_u32_dec(rel_ver.valid_consecutive_frames);
        (void)drv_uart1_write_str(fault_ok ? " PASS\r\n" : " FAIL\r\n", 20U);
    } else {
        summary.i2c_fault_recovery = ST_SKIPPED;
        (void)drv_uart1_write_str("I2C_FAULT SKIPPED (fault injection not enabled)\r\n", 20U);
    }

    /* 3. P0-4d: TIM3_CH3 PWM -> RC -> ADC1 + DMA1 (check calibration init before sampling!) */
    loopback_status_t init_st = drv_pwm_adc_dma_init(clk->apb1_hz, 20U);
    if (init_st != LOOPBACK_OK) {
        summary.pwm_adc_dma = ST_FAIL;
        (void)drv_uart1_write_str("PWM_ADC init_err=", 20U);
        drv_uart1_write_u32_dec((uint32_t)init_st);
        (void)drv_uart1_write_str(" FAIL\r\n", 20U);
    } else {
        pwm_adc_report_t adc_rep = {0U, {0U, 0U, 0U}, 0U, 0U, 0U};
        loopback_status_t lst = drv_pwm_adc_dma_run_steps(&adc_rep, 50U);
        summary.pwm_adc_dma = (lst == LOOPBACK_OK) ? ST_PASS : ST_FAIL;
        (void)drv_uart1_write_str("PWM_ADC pa0=", 20U);
        drv_uart1_write_u32_dec(adc_rep.midref_pa0_avg);
        (void)drv_uart1_write_str("[", 20U);
        drv_uart1_write_u32_dec(adc_rep.midref_pa0_steps[0]);
        (void)drv_uart1_write_str(",", 20U);
        drv_uart1_write_u32_dec(adc_rep.midref_pa0_steps[1]);
        (void)drv_uart1_write_str(",", 20U);
        drv_uart1_write_u32_dec(adc_rep.midref_pa0_steps[2]);
        (void)drv_uart1_write_str("] s25=", 20U);
        drv_uart1_write_u32_dec(adc_rep.pwm_25_pa1_avg);
        (void)drv_uart1_write_str(" s50=", 20U);
        drv_uart1_write_u32_dec(adc_rep.pwm_50_pa1_avg);
        (void)drv_uart1_write_str(" s75=", 20U);
        drv_uart1_write_u32_dec(adc_rep.pwm_75_pa1_avg);
        (void)drv_uart1_write_str(" st=", 20U);
        drv_uart1_write_u32_dec((uint32_t)lst);
        (void)drv_uart1_write_str((lst == LOOPBACK_OK) ? " PASS\r\n" : " FAIL\r\n", 20U);
    }

    /* 4. P0-4e & S11: CAN1 internal loopback + separate bitrate target & clock verification */
    can_loopback_result_t can_res = {
        .rx_valid = false,
        .loopback_payload_ok = false,
        .target_bps_met = false,
        .tx_std_id = 0U,
        .rx_std_id = 0U,
        .dlc = 0U,
        .rx_data = {0U},
        .target_bps = CAN1_NOMINAL_TARGET_BPS,
        .configured_bps = 0U
    };
    can_test_status_t cst = drv_can1_loopback_selftest(clk->apb1_hz, &can_res, 50U);
    if (!clk->clock_verified) {
        summary.can1_loopback = ((cst == CAN_TEST_OK) || (cst == CAN_TEST_ERR_BITRATE_TARGET))
            ? ST_BLOCKED
            : ST_FAIL;
    } else {
        summary.can1_loopback = (cst == CAN_TEST_OK) ? ST_PASS : ST_FAIL;
    }
    (void)drv_uart1_write_str("CAN1_LOOPBACK st=", 20U);
    drv_uart1_write_u32_dec((uint32_t)cst);
    if (can_res.rx_valid) {
        (void)drv_uart1_write_str(" id=0x", 20U);
        drv_uart1_write_u32_hex(can_res.rx_std_id, 3U);
        (void)drv_uart1_write_str(" dlc=", 20U);
        drv_uart1_write_u32_dec(can_res.dlc);
    } else {
        (void)drv_uart1_write_str(" rx=N/A", 20U);
    }
    if (summary.can1_loopback == ST_PASS) {
        (void)drv_uart1_write_str(" PASS\r\n", 20U);
    } else if (summary.can1_loopback == ST_BLOCKED) {
        (void)drv_uart1_write_str(" BLOCKED\r\n", 20U);
    } else {
        (void)drv_uart1_write_str(" FAIL\r\n", 20U);
    }

    (void)drv_uart1_write_str("CAN1_TIMING clk_verified=", 20U);
    drv_uart1_write_u32_dec(clk->clock_verified ? 1U : 0U);
    (void)drv_uart1_write_str(" loop_data=", 20U);
    if (!can_res.rx_valid) {
        (void)drv_uart1_write_str("NA", 20U);
    } else {
        (void)drv_uart1_write_str(can_res.loopback_payload_ok ? "OK" : "MISMATCH", 20U);
    }
    (void)drv_uart1_write_str(" cfg_bps=", 20U);
    drv_uart1_write_u32_dec(can_res.configured_bps);
    (void)drv_uart1_write_str(" target_bps=", 20U);
    drv_uart1_write_u32_dec(can_res.target_bps);
    (void)drv_uart1_write_str(" actual_bus_bps=UNVERIFIED ", 20U);
    if (!clk->clock_verified) {
        (void)drv_uart1_write_str("CLOCK_UNVERIFIED\r\n", 20U);
    } else if (!can_res.rx_valid || !can_res.loopback_payload_ok) {
        (void)drv_uart1_write_str("LOOPBACK_FAILED\r\n", 20U);
    } else if (can_res.target_bps_met) {
        (void)drv_uart1_write_str("TARGET_MET\r\n", 20U);
    } else {
        (void)drv_uart1_write_str("DEGRADED_TARGET_UNMET\r\n", 20U);
    }

    summary.overall = compute_overall(&summary);
    if ((!clk->clock_verified) && (summary.overall == ST_PASS)) {
        summary.overall = ST_BLOCKED;
    }
    const selftest_item_status_t all_items[6] = {
        summary.flash_id,
        summary.flash_rw,
        summary.sht30_read,
        summary.i2c_fault_recovery,
        summary.pwm_adc_dma,
        summary.can1_loopback
    };
    uint32_t executed_cnt = 0U;
    uint32_t blocked_cnt = 0U;
    uint32_t skipped_cnt = 0U;
    for (size_t i = 0U; i < 6U; i++) {
        if (all_items[i] == ST_SKIPPED) {
            skipped_cnt++;
        } else if (all_items[i] == ST_BLOCKED) {
            blocked_cnt++;
        } else {
            executed_cnt++;
        }
    }
    (void)drv_uart1_write_str("[SCHFIRM] SelfTest Overall=", 20U);
    if (summary.overall == ST_PASS) {
        (void)drv_uart1_write_str((skipped_cnt > 0U) ? "PASS_SUBSET" : "PASS", 20U);
    } else if (summary.overall == ST_BLOCKED) {
        (void)drv_uart1_write_str("BLOCKED", 20U);
    } else {
        (void)drv_uart1_write_str("FAIL", 20U);
    }
    (void)drv_uart1_write_str(" executed=", 20U);
    drv_uart1_write_u32_dec(executed_cnt);
    (void)drv_uart1_write_str("/6 blocked=", 20U);
    drv_uart1_write_u32_dec(blocked_cnt);
    (void)drv_uart1_write_str(" skipped=", 20U);
    drv_uart1_write_u32_dec(skipped_cnt);
    (void)drv_uart1_write_str("\r\n", 20U);

    if (out_summary != NULL) {
        *out_summary = summary;
    }
}
