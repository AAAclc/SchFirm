#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "mock_stm32f1xx.h"
#include "bsp_dock_v2.h"
#include "drv_uart1.h"
#include "drv_spi_w25q64.h"
#include "drv_i2c_sht30.h"
#include "drv_pwm_adc_dma.h"
#include "drv_can1.h"
#include "app_selftest.h"

/* Hardware register storage */
Mock_RCC_TypeDef g_mock_rcc;
Mock_FLASH_TypeDef g_mock_flash;
Mock_AFIO_TypeDef g_mock_afio;
Mock_GPIO_TypeDef g_mock_gpioa;
Mock_GPIO_TypeDef g_mock_gpiob;
Mock_USART_TypeDef g_mock_usart1;
Mock_SPI_TypeDef g_mock_spi1;
Mock_I2C_TypeDef g_mock_i2c1;
Mock_TIM_TypeDef g_mock_tim3;
Mock_ADC_TypeDef g_mock_adc1;
Mock_DMA_TypeDef g_mock_dma1;
Mock_DMA_Channel_TypeDef g_mock_dma1_ch1;
Mock_CAN_TypeDef g_mock_can1;
uint32_t SystemCoreClock = 8000000UL;

void mock_rcc_on_cr_write(void) {}
void mock_rcc_on_cfgr_write(void) {}
uint32_t SysTick_Config(uint32_t ticks) { (void)ticks; return 0U; }

/* -------------------- Mock Environment State -------------------- */
static uint32_t g_now_ms = 0U;
static uint32_t g_millis_step = 1U;
static bool g_irq_disabled = false;

/* UART capture buffer */
static char g_uart_log[4096];
static size_t g_uart_len = 0U;

/* Opt-in only. Run in an empty test directory, before the next mock reset. */
#ifdef SCHFIRM_EXPORT_UART_LOGS
static void capture_uart(const char *name)
{
    FILE *file = fopen(name, "wb");
    assert(file != NULL);
    size_t written = fwrite(g_uart_log, 1U, g_uart_len, file);
    int closed = fclose(file);
    assert(written == g_uart_len && closed == 0);
}
#else
#define capture_uart(name) ((void)0)
#endif

/* SPI W25Q64 emulator */
typedef struct {
    bool cs_active;
    uint8_t cmd;
    uint32_t byte_index;
    uint32_t addr;
    uint8_t jedec[3];
    bool force_spi_timeout;
    bool inject_readback_bitflip;
    uint8_t sector_mem[256];
    uint32_t wren_count;
    uint32_t erase_count;
    uint32_t pp_count;
    uint32_t read_count;
    uint32_t last_erase_addr;
    uint32_t last_pp_addr;
} spi_mock_t;
static spi_mock_t g_spi;

/* I2C1 + SHT30 emulator + RM0008 event trace */
#define I2C_EVENT_CAP 128U
typedef struct {
    bool fault_held;
    bool sda_stuck_after_release;
    bool nack_next_write;
    bool nack_next_read;
    bool hang_second_btf;
    uint8_t frame_queue[8][6];
    uint8_t frame_nack[8];
    uint32_t frame_extra_delay_ms[8];
    uint8_t frame_count;
    uint8_t frame_cursor;
    uint8_t active_frame[6];
    uint8_t read_pos;
    bool in_read_txn;
    bool read_seen_first_btf;
    uint32_t recovery_clocks_seen;
    char events[I2C_EVENT_CAP][24];
    uint32_t event_count;
} i2c_mock_t;
static i2c_mock_t g_i2c;

/* ADC + DMA mock */
typedef struct {
    bool hang_rstcal;
    bool hang_cal;
    bool hang_dma;
    bool corrupt_out_of_range;
    bool pa0_tracks_pa1;
    uint32_t dma_start_count;
    uint16_t pa0_value;
} adc_mock_t;
static adc_mock_t g_adc;

/* CAN1 mock */
typedef struct {
    bool hang_init_enter;
    bool hang_init_exit;
    bool hang_tx_tme;
    bool hang_rx_empty;
    bool corrupt_rx_payload;
} can_mock_t;
static can_mock_t g_can;

static void i2c_log_event(const char *ev)
{
    if (g_i2c.event_count < I2C_EVENT_CAP) {
        strncpy(g_i2c.events[g_i2c.event_count], ev, 23U);
        g_i2c.events[g_i2c.event_count][23U] = '\0';
        g_i2c.event_count++;
    }
}

static void build_sht30_frame(uint8_t out[6], uint16_t raw_t, uint16_t raw_rh, bool bad_crc)
{
    out[0] = (uint8_t)(raw_t >> 8U);
    out[1] = (uint8_t)(raw_t & 0xFFU);
    out[2] = drv_sht30_crc8(&out[0], 2U);
    out[3] = (uint8_t)(raw_rh >> 8U);
    out[4] = (uint8_t)(raw_rh & 0xFFU);
    out[5] = drv_sht30_crc8(&out[3], 2U);
    if (bad_crc) {
        out[2] ^= 0xFFU;
    }
}

static void reset_all_mocks(void)
{
    memset(&g_mock_rcc, 0, sizeof(g_mock_rcc));
    memset(&g_mock_gpioa, 0, sizeof(g_mock_gpioa));
    memset(&g_mock_gpiob, 0, sizeof(g_mock_gpiob));
    memset(&g_mock_usart1, 0, sizeof(g_mock_usart1));
    memset(&g_mock_spi1, 0, sizeof(g_mock_spi1));
    memset(&g_mock_i2c1, 0, sizeof(g_mock_i2c1));
    memset(&g_mock_tim3, 0, sizeof(g_mock_tim3));
    memset(&g_mock_adc1, 0, sizeof(g_mock_adc1));
    memset(&g_mock_dma1, 0, sizeof(g_mock_dma1));
    memset(&g_mock_dma1_ch1, 0, sizeof(g_mock_dma1_ch1));
    memset(&g_mock_can1, 0, sizeof(g_mock_can1));

    g_now_ms = 0U;
    g_millis_step = 1U;
    g_irq_disabled = false;
    g_uart_len = 0U;
    g_uart_log[0] = '\0';

    USART1->SR = USART_SR_TXE;
    SPI1->SR = SPI_SR_TXE;
    GPIOB->IDR = GPIO_IDR_IDR7; /* SDA idle high */
    CAN1->TSR = CAN_TSR_TME0;

    memset(&g_spi, 0, sizeof(g_spi));
    g_spi.jedec[0] = W25Q64_JEDEC_MFR_WINBOND;
    g_spi.jedec[1] = W25Q64_JEDEC_MEM_TYPE;
    g_spi.jedec[2] = W25Q64_JEDEC_CAPACITY;
    memset(g_spi.sector_mem, 0xFF, sizeof(g_spi.sector_mem));

    memset(&g_i2c, 0, sizeof(g_i2c));
    /* Default valid SHT30 frame: ~25.00 degC (raw 0x6666), ~50.00 %RH (raw 0x8000) */
    for (uint8_t i = 0U; i < 8U; i++) {
        build_sht30_frame(g_i2c.frame_queue[i], 0x6666U, 0x8000U, false);
        g_i2c.frame_nack[i] = 0U;
    }
    g_i2c.frame_count = 8U;

    memset(&g_adc, 0, sizeof(g_adc));
    g_adc.pa0_value = 2048U;

    memset(&g_can, 0, sizeof(g_can));
}

/* -------------------- BSP & Hook Implementations -------------------- */
uint32_t bsp_millis(void)
{
    uint32_t v = g_now_ms;
    g_now_ms += g_millis_step;
    return v;
}

void bsp_delay_ms(uint32_t ms)
{
    g_now_ms += ms;
}

void bsp_delay_us(uint32_t us)
{
    (void)us;
}

void bsp_i2c_fault_inject_assert(void)
{
    g_i2c.fault_held = true;
    GPIOB->IDR &= ~GPIO_IDR_IDR7;
    I2C1->SR2 |= I2C_SR2_BUSY;
}

void bsp_i2c_fault_inject_release(void)
{
    g_i2c.fault_held = false;
    if (!g_i2c.sda_stuck_after_release) {
        GPIOB->IDR |= GPIO_IDR_IDR7;
        I2C1->SR2 &= ~I2C_SR2_BUSY;
    }
}

void mock_on_irq_change(bool disabled)
{
    g_irq_disabled = disabled;
    if (g_i2c.in_read_txn) {
        i2c_log_event(disabled ? "IRQ_OFF" : "IRQ_ON");
    }
}

void mock_uart1_on_tx(uint8_t byte)
{
    if (g_uart_len + 1U < sizeof(g_uart_log)) {
        g_uart_log[g_uart_len++] = (char)byte;
        g_uart_log[g_uart_len] = '\0';
    }
}

void mock_spi1_cs(bool high)
{
    g_spi.cs_active = !high;
    if (!high) {
        g_spi.cmd = 0U;
        g_spi.byte_index = 0U;
        g_spi.addr = 0U;
    }
}

void mock_spi1_on_tx(uint8_t tx)
{
    if (g_spi.force_spi_timeout) {
        SPI1->SR &= ~SPI_SR_RXNE;
        return;
    }

    uint8_t rx = 0xFFU;
    if (g_spi.byte_index == 0U) {
        g_spi.cmd = tx;
        if (tx == 0x06U) {
            g_spi.wren_count++;
        } else if (tx == 0x20U) {
            g_spi.erase_count++;
        } else if (tx == 0x02U) {
            g_spi.pp_count++;
        } else if (tx == 0x03U) {
            g_spi.read_count++;
        }
    } else {
        if (g_spi.cmd == 0x9FU) {
            if (g_spi.byte_index <= 3U) {
                rx = g_spi.jedec[g_spi.byte_index - 1U];
            }
        } else if (g_spi.cmd == 0x05U) {
            rx = 0x00U; /* Ready (BUSY=0) */
        } else if ((g_spi.cmd == 0x20U) || (g_spi.cmd == 0x02U) || (g_spi.cmd == 0x03U)) {
            if (g_spi.byte_index <= 3U) {
                g_spi.addr = (g_spi.addr << 8U) | (uint32_t)tx;
                if (g_spi.byte_index == 3U) {
                    if (g_spi.cmd == 0x20U) {
                        g_spi.last_erase_addr = g_spi.addr;
                        memset(g_spi.sector_mem, 0xFF, sizeof(g_spi.sector_mem));
                    } else if (g_spi.cmd == 0x02U) {
                        g_spi.last_pp_addr = g_spi.addr;
                    }
                }
            } else {
                uint32_t off = g_spi.byte_index - 4U;
                if (off < sizeof(g_spi.sector_mem)) {
                    if (g_spi.cmd == 0x02U) {
                        g_spi.sector_mem[off] = tx;
                    } else if (g_spi.cmd == 0x03U) {
                        rx = g_spi.sector_mem[off];
                        if (g_spi.inject_readback_bitflip && (off == 3U)) {
                            rx ^= 0x01U;
                        }
                    }
                }
            }
        }
    }

    g_spi.byte_index++;
    SPI1->DR = rx;
    SPI1->SR |= SPI_SR_TXE | SPI_SR_RXNE;
}

void mock_i2c_on_recovery_clock(uint8_t clock_num)
{
    g_i2c.recovery_clocks_seen = clock_num;
    if (!g_i2c.fault_held && !g_i2c.sda_stuck_after_release && (clock_num >= 3U)) {
        GPIOB->IDR |= GPIO_IDR_IDR7;
        I2C1->SR2 &= ~I2C_SR2_BUSY;
    }
}

void mock_i2c_on_cr1_action(uint32_t action)
{
    if (action == I2C_CR1_START) {
        I2C1->SR1 &= ~(I2C_SR1_AF | I2C_SR1_ADDR | I2C_SR1_BTF | I2C_SR1_RXNE | I2C_SR1_TXE);
        I2C1->SR1 |= I2C_SR1_SB;
        if (g_i2c.in_read_txn) {
            i2c_log_event("START");
        }
    } else if (action == I2C_CR1_STOP) {
        if (g_i2c.in_read_txn) {
            i2c_log_event("STOP");
        }
        I2C1->SR1 &= ~(I2C_SR1_SB | I2C_SR1_ADDR | I2C_SR1_BTF | I2C_SR1_RXNE | I2C_SR1_TXE);
    } else if (action == 0U) {
        if (g_i2c.in_read_txn) {
            i2c_log_event("CLR_ACK");
        }
    }
}

void mock_i2c_on_dr_write(uint8_t val)
{
    I2C1->SR1 &= ~I2C_SR1_SB;
    if ((I2C1->SR1 & I2C_SR1_ADDR) == 0U && ((val >> 1U) == SHT30_I2C_ADDR_7BIT)) {
        bool is_read = ((val & 0x01U) != 0U);
        if (!is_read) {
            if (g_i2c.nack_next_write ||
                (g_i2c.frame_cursor < g_i2c.frame_count && g_i2c.frame_nack[g_i2c.frame_cursor])) {
                I2C1->SR1 |= I2C_SR1_AF;
                if (g_i2c.frame_cursor < g_i2c.frame_count && g_i2c.frame_nack[g_i2c.frame_cursor]) {
                    g_i2c.frame_cursor++;
                }
                return;
            }
            I2C1->SR1 |= I2C_SR1_ADDR | I2C_SR1_TXE;
        } else {
            if (g_i2c.nack_next_read) {
                I2C1->SR1 |= I2C_SR1_AF;
                return;
            }
            g_i2c.in_read_txn = true;
            g_i2c.read_pos = 0U;
            g_i2c.read_seen_first_btf = false;
            g_i2c.event_count = 0U;
            i2c_log_event("START");
            i2c_log_event("ADDR_R");
            uint8_t idx = (g_i2c.frame_cursor < g_i2c.frame_count) ? g_i2c.frame_cursor++ : 0U;
            if (g_i2c.frame_extra_delay_ms[idx] > 0U) {
                g_now_ms += g_i2c.frame_extra_delay_ms[idx];
            }
            memcpy(g_i2c.active_frame, g_i2c.frame_queue[idx], 6U);
            I2C1->SR1 |= I2C_SR1_ADDR;
            I2C1->SR1 &= ~(I2C_SR1_RXNE | I2C_SR1_BTF);
        }
    } else {
        /* Write payload byte */
        I2C1->SR1 |= I2C_SR1_TXE | I2C_SR1_BTF;
    }
}

void mock_i2c_on_wait_flag(uint32_t flag)
{
    if (!g_i2c.in_read_txn) {
        return;
    }
    if (flag == I2C_SR1_RXNE) {
        i2c_log_event("WAIT_RXNE");
        I2C1->SR1 |= I2C_SR1_RXNE;
    } else if (flag == I2C_SR1_BTF) {
        if (!g_i2c.read_seen_first_btf) {
            i2c_log_event("WAIT_BTF_1");
            g_i2c.read_seen_first_btf = true;
            I2C1->SR1 |= I2C_SR1_BTF;
        } else {
            if (g_i2c.hang_second_btf) {
                /* Keep BTF=0 so driver hits bounded guard & restores IRQ */
                return;
            }
            i2c_log_event("WAIT_BTF_2");
            I2C1->SR1 |= I2C_SR1_BTF;
        }
    }
}

uint8_t mock_i2c_on_dr_read(void)
{
    char label[24];
    snprintf(label, sizeof(label), "DR_R_%u", (unsigned)g_i2c.read_pos);
    i2c_log_event(label);
    I2C1->SR1 &= ~(I2C_SR1_RXNE | I2C_SR1_BTF);
    uint8_t v = (g_i2c.read_pos < 6U) ? g_i2c.active_frame[g_i2c.read_pos++] : 0U;
    if (g_i2c.read_pos >= 6U) {
        g_i2c.in_read_txn = false;
    }
    return v;
}

void mock_adc_on_cal_poll(uint32_t flag)
{
    if ((flag == ADC_CR2_RSTCAL) && !g_adc.hang_rstcal) {
        ADC1->CR2 &= ~ADC_CR2_RSTCAL;
    } else if ((flag == ADC_CR2_CAL) && !g_adc.hang_cal) {
        ADC1->CR2 &= ~ADC_CR2_CAL;
    }
}

void mock_adc_dma_on_start(volatile uint16_t *buf, uint32_t num_samples, uint16_t tim3_ccr3)
{
    g_adc.dma_start_count++;
    if (g_adc.hang_dma) {
        DMA1->ISR &= ~DMA_ISR_TCIF1;
        return;
    }
    uint16_t pa1 = (uint16_t)(((uint32_t)tim3_ccr3 * 4095UL) / 1000UL);
    if (g_adc.corrupt_out_of_range) {
        pa1 = 200U;
    }
    uint16_t pa0 = g_adc.pa0_tracks_pa1 ? pa1 : g_adc.pa0_value;
    for (uint32_t i = 0U; i < num_samples; i++) {
        buf[i * 2U] = pa0;
        buf[(i * 2U) + 1U] = pa1;
    }
    DMA1->ISR |= DMA_ISR_TCIF1;
}

void mock_can1_on_mcr_write(void)
{
    if ((CAN1->MCR & CAN_MCR_INRQ) != 0U) {
        if (!g_can.hang_init_enter) {
            CAN1->MSR |= CAN_MSR_INAK;
        }
    } else {
        if (!g_can.hang_init_exit) {
            CAN1->MSR &= ~CAN_MSR_INAK;
        }
    }
}

void mock_can1_on_txrq(void)
{
    if (g_can.hang_rx_empty) {
        CAN1->RF0R &= ~CAN_RF0R_FMP0;
        return;
    }
    /* Copy internal loopback mailbox -> FIFO0 */
    CAN1->sFIFOMailBox[0].RIR = CAN1->sTxMailBox[0].TIR & ~CAN_TI0R_TXRQ;
    CAN1->sFIFOMailBox[0].RDTR = CAN1->sTxMailBox[0].TDTR;
    CAN1->sFIFOMailBox[0].RDLR = CAN1->sTxMailBox[0].TDLR;
    CAN1->sFIFOMailBox[0].RDHR = g_can.corrupt_rx_payload
        ? (CAN1->sTxMailBox[0].TDHR ^ 0x00FF0000UL)
        : CAN1->sTxMailBox[0].TDHR;
    CAN1->RF0R |= 1U;
}

/* ==================== P0-4a Tests: Flash Write Gate ==================== */
static void test_p0_4a_flash_write_gates(void)
{
    const bsp_clock_info_t clk = {72000000UL, 72000000UL, 36000000UL, 72000000UL, true, true};
    selftest_summary_t sum;

    /* Case 1: Unauthorized -> SKIPPED, 0 WREN/ERASE/PP, default subset executed=4/6 blocked=0 skipped=2 */
    reset_all_mocks();
    selftest_options_t opts = {false, true, W25Q64_AUTHORIZED_TEST_SECTOR_ADDR, false};
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_id == ST_PASS);
    assert(sum.flash_rw == ST_SKIPPED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);
    assert(strstr(g_uart_log, "FLASH_RW SKIPPED") != NULL);
    assert(strstr(g_uart_log, "Overall=PASS_SUBSET executed=4/6 blocked=0 skipped=2") != NULL);
    capture_uart("subset-4.txt");

    /* Direct API unauthorized guard */
    w25q64_write_guard_t guard = {false, true, true, W25Q64_AUTHORIZED_TEST_SECTOR_ADDR};
    assert(drv_w25q64_test_authorized_sector(&guard, NULL, NULL) == FLASH_ERR_NOT_AUTHORIZED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);

    /* Case 2: JEDEC mismatch (0x000000) -> BLOCKED, 0 WREN/ERASE/PP */
    reset_all_mocks();
    g_spi.jedec[0] = 0x00U;
    g_spi.jedec[1] = 0x00U;
    g_spi.jedec[2] = 0x00U;
    opts.allow_flash_sector_write = true;
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_id == ST_FAIL);
    assert(sum.flash_rw == ST_BLOCKED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);
    assert(strstr(g_uart_log, "FLASH_RW BLOCKED") != NULL);

    /* Case 3: JEDEC timeout -> BLOCKED, 0 WREN/ERASE/PP */
    reset_all_mocks();
    g_spi.force_spi_timeout = true;
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_id == ST_FAIL);
    assert(sum.flash_rw == ST_BLOCKED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);

    /* Direct API unverified JEDEC guard */
    guard.allow_flash_write = true;
    guard.jedec_verified = false;
    assert(drv_w25q64_test_authorized_sector(&guard, NULL, NULL) == FLASH_ERR_ID_MISMATCH);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);

    /* Case 4: Unconfirmed sector range / wrong address -> BLOCKED, 0 WREN/ERASE/PP & blocked=1 (NOT executed=6/6!) */
    reset_all_mocks();
    opts.allow_flash_sector_write = true;
    opts.flash_test_sector_confirmed = false;
    opts.run_i2c_fault_injection = true;
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_id == ST_PASS);
    assert(sum.flash_rw == ST_BLOCKED);
    assert(sum.overall == ST_BLOCKED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);
    assert(strstr(g_uart_log, "Overall=BLOCKED executed=5/6 blocked=1 skipped=0") != NULL);

    reset_all_mocks();
    opts.run_i2c_fault_injection = false;
    opts.flash_test_sector_confirmed = true;
    opts.flash_test_sector_addr = 0x001000UL; /* Non-authorized sector */
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_rw == ST_BLOCKED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);
    assert(strstr(g_uart_log, "Overall=BLOCKED executed=4/6 blocked=1 skipped=1") != NULL);
    capture_uart("blocked.txt");

    guard.jedec_verified = true;
    guard.sector_range_confirmed = true;
    guard.sector_addr = 0x001000UL;
    assert(drv_w25q64_test_authorized_sector(&guard, NULL, NULL) == FLASH_ERR_RANGE_UNCONFIRMED);
    assert(g_spi.wren_count == 0U && g_spi.erase_count == 0U && g_spi.pp_count == 0U);

    /* Case 5: Authorized + verified JEDEC + confirmed 0x7FF000 + I2C fault enabled -> full 6/6 PASS */
    reset_all_mocks();
    opts.flash_test_sector_addr = W25Q64_AUTHORIZED_TEST_SECTOR_ADDR;
    opts.run_i2c_fault_injection = true;
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_id == ST_PASS);
    assert(sum.flash_rw == ST_PASS);
    assert(sum.overall == ST_PASS);
    assert(g_spi.wren_count == 2U && g_spi.erase_count == 1U && g_spi.pp_count == 1U);
    assert(g_spi.last_erase_addr == W25Q64_AUTHORIZED_TEST_SECTOR_ADDR);
    assert(g_spi.last_pp_addr == W25Q64_AUTHORIZED_TEST_SECTOR_ADDR);
    assert(strstr(g_uart_log, "Overall=PASS executed=6/6 blocked=0 skipped=0") != NULL);
    opts.run_i2c_fault_injection = false;

    /* Case 6: Injected readback bitflip -> FLASH_ERR_VERIFY_CRC / ST_FAIL */
    reset_all_mocks();
    g_spi.inject_readback_bitflip = true;
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.flash_rw == ST_FAIL);
    assert(sum.overall == ST_FAIL);

    printf("[PASS] P0-4a Flash write gates & CRC32 verification\n");
}

/* ==================== P0-4b Tests: I2C Fault & 3-Frame Recovery ==================== */
static void test_p0_4b_i2c_recovery_and_validation(void)
{
    const uint32_t apb1_hz = 36000000UL;

    /* Case 1: Fault held -> finite 9-clock exit with I2C_ERR_BUS_STUCK */
    reset_all_mocks();
    bsp_i2c_fault_inject_assert();
    i2c_recovery_verify_t ver;
    i2c_status_t st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 300U, &ver);
    assert(st == I2C_ERR_BUS_STUCK);
    assert(ver.bus_recovery.clocks_sent == I2C_MAX_RECOVERY_CLOCKS);
    assert(!ver.bus_recovery.sda_released);
    assert(!ver.bus_recovery.stop_sent);
    assert(ver.valid_consecutive_frames == 0U);

    /* Case 2: Released (SDA high) but SHT30 NACK -> FAIL */
    reset_all_mocks();
    g_i2c.nack_next_write = true;
    st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 300U, &ver);
    assert(ver.bus_recovery.sda_released);
    assert(st == I2C_ERR_NACK);
    assert(ver.valid_consecutive_frames == 0U);

    /* Case 3: Released (SDA high) but CRC error -> FAIL */
    reset_all_mocks();
    build_sht30_frame(g_i2c.frame_queue[0], 0x6666U, 0x8000U, true);
    st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 300U, &ver);
    assert(st == I2C_ERR_CRC);
    assert(ver.valid_consecutive_frames == 0U);

    /* Case 4: Released (SDA high), valid CRC, but out-of-range temperature (-45.00 C < -40 C) -> FAIL */
    reset_all_mocks();
    build_sht30_frame(g_i2c.frame_queue[0], 0x0000U, 0x8000U, false);
    st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 300U, &ver);
    assert(st == I2C_ERR_RANGE);
    assert(ver.valid_consecutive_frames == 0U);

    /* Case 5: Frame 1 valid, Frame 2 NACK -> FAIL with valid_consecutive_frames == 1 < 3 */
    reset_all_mocks();
    g_i2c.frame_nack[1] = 1U;
    st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 300U, &ver);
    assert(st == I2C_ERR_NACK);
    assert(ver.valid_consecutive_frames == 1U);

    /* Case 6: Full self-test fault hold -> release -> 3 consecutive valid in-range frames -> PASS */
    reset_all_mocks();
    const bsp_clock_info_t clk = {72000000UL, 72000000UL, 36000000UL, 72000000UL, true, true};
    const selftest_options_t opts = {false, false, 0U, true};
    selftest_summary_t sum;
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.sht30_read == ST_PASS);
    assert(sum.i2c_fault_recovery == ST_PASS);
    assert(sum.overall == ST_PASS);
    assert(strstr(g_uart_log, "I2C_FAULT held_st=3 rel_st=0 valid_frames=3 PASS") != NULL);
    assert(strstr(g_uart_log, "Overall=PASS_SUBSET executed=5/6 blocked=0 skipped=1") != NULL);
    capture_uart("subset-5.txt");

    /* Case 7 (Audit F5): Unified total_timeout_ms budget enforcement across recovery + 20ms wait + reads */
    /* 7a: 3 frames with tight 60 ms budget (3*20ms + overhead > 60ms) -> MUST return I2C_ERR_TIMEOUT */
    reset_all_mocks();
    st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 60U, &ver);
    assert(st == I2C_ERR_TIMEOUT);
    assert(ver.valid_consecutive_frames < 3U);

    /* 7b: Default 300 ms budget with 240 ms extra stall on frame 3 (total > 300ms) -> MUST return I2C_ERR_TIMEOUT */
    reset_all_mocks();
    g_i2c.frame_extra_delay_ms[2] = 240U;
    st = drv_i2c1_verify_recovery(apb1_hz, 3U, 50U, 300U, &ver);
    assert(st == I2C_ERR_TIMEOUT);
    assert(ver.valid_consecutive_frames == 2U);

    /* 7c: 1 frame with 5 ms total budget (< 20ms SHT30 meas delay) -> MUST return I2C_ERR_TIMEOUT */
    reset_all_mocks();
    st = drv_i2c1_verify_recovery(apb1_hz, 1U, 50U, 5U, &ver);
    assert(st == I2C_ERR_TIMEOUT);
    assert(ver.valid_consecutive_frames == 0U);

    printf("[PASS] P0-4b I2C fault injection, 3-consecutive-frame recovery & total deadline\n");
}

/* ==================== P0-4c Tests: RM0008/HAL 6-Byte I2C RX Sequence ==================== */
static void test_p0_4c_i2c_rm0008_sequence_and_timeout(void)
{
    const uint32_t apb1_hz = 36000000UL;

    /* Case 1: Verify exact RM0008 §26.3.3 Method 2 / HAL event order for 6-byte SHT30 read */
    reset_all_mocks();
    sht30_reading_t reading = {0, 0U, 0U, 0U};
    i2c_status_t st = drv_sht30_read_single(apb1_hz, &reading, 50U);
    assert(st == I2C_OK);
    assert(!g_irq_disabled);
    assert(reading.raw_temp == 0x6666U);
    assert(reading.raw_rh == 0x8000U);

    static const char *expected_seq[] = {
        "START",
        "ADDR_R",
        "WAIT_RXNE", "DR_R_0",
        "WAIT_RXNE", "DR_R_1",
        "WAIT_RXNE", "DR_R_2",
        "WAIT_BTF_1",
        "CLR_ACK",
        "IRQ_OFF",
        "DR_R_3",
        "WAIT_BTF_2",
        "STOP",
        "DR_R_4",
        "IRQ_ON",
        "DR_R_5"
    };
    const uint32_t expected_len = (uint32_t)(sizeof(expected_seq) / sizeof(expected_seq[0]));
    assert(g_i2c.event_count == expected_len);
    for (uint32_t i = 0U; i < expected_len; i++) {
        assert(strcmp(g_i2c.events[i], expected_seq[i]) == 0);
    }

    /* Case 2: Second BTF hang in critical section -> clean timeout, IRQ restored, retry succeeds */
    reset_all_mocks();
    g_i2c.hang_second_btf = true;
    st = drv_sht30_read_single(apb1_hz, &reading, 50U);
    assert(st == I2C_ERR_TIMEOUT);
    assert(!g_irq_disabled); /* Critical: IRQ MUST be re-enabled on timeout exit */

    g_i2c.hang_second_btf = false;
    st = drv_sht30_read_single(apb1_hz, &reading, 50U);
    assert(st == I2C_OK);
    assert(!g_irq_disabled);

    printf("[PASS] P0-4c STM32F103 RM0008/HAL I2C1 last-3-bytes sequence & BTF timeout\n");
}

/* ==================== P0-4d Tests: ADC Calibration Timeout Propagation ==================== */
static void test_p0_4d_adc_calibration_timeouts(void)
{
    const bsp_clock_info_t clk = {72000000UL, 72000000UL, 36000000UL, 72000000UL, true, true};
    const selftest_options_t opts = {false, false, 0U, false};
    selftest_summary_t sum;
    pwm_adc_report_t rep;

    /* Case 1: RSTCAL timeout -> init fails, run_steps returns NOT_INIT, DMA never starts */
    reset_all_mocks();
    g_adc.hang_rstcal = true;
    assert(drv_pwm_adc_dma_init(clk.apb1_hz, 20U) == LOOPBACK_ERR_RSTCAL_TIMEOUT);
    assert(drv_pwm_adc_dma_run_steps(&rep, 50U) == LOOPBACK_ERR_NOT_INIT);
    assert(g_adc.dma_start_count == 0U);

    app_selftest_run(&clk, &opts, &sum);
    assert(sum.pwm_adc_dma == ST_FAIL);
    assert(g_adc.dma_start_count == 0U);
    assert(strstr(g_uart_log, "PWM_ADC init_err=3 FAIL") != NULL);

    /* Case 2: CAL timeout -> init fails, run_steps returns NOT_INIT, DMA never starts */
    reset_all_mocks();
    g_adc.hang_cal = true;
    assert(drv_pwm_adc_dma_init(clk.apb1_hz, 20U) == LOOPBACK_ERR_CAL_TIMEOUT);
    assert(drv_pwm_adc_dma_run_steps(&rep, 50U) == LOOPBACK_ERR_NOT_INIT);
    assert(g_adc.dma_start_count == 0U);

    app_selftest_run(&clk, &opts, &sum);
    assert(sum.pwm_adc_dma == ST_FAIL);
    assert(g_adc.dma_start_count == 0U);
    assert(strstr(g_uart_log, "PWM_ADC init_err=4 FAIL") != NULL);

    /* Case 3: Normal calibration + 3-step monotonic sampling -> PASS */
    reset_all_mocks();
    assert(drv_pwm_adc_dma_init(clk.apb1_hz, 20U) == LOOPBACK_OK);
    assert(drv_pwm_adc_dma_run_steps(&rep, 50U) == LOOPBACK_OK);
    assert(g_adc.dma_start_count == 3U);
    assert(rep.midref_pa0_avg == 2048U);
    assert(rep.pwm_25_pa1_avg < rep.pwm_50_pa1_avg && rep.pwm_50_pa1_avg < rep.pwm_75_pa1_avg);

    /* Case 4: Out-of-range PA1 -> LOOPBACK_ERR_OUT_OF_RANGE */
    reset_all_mocks();
    g_adc.corrupt_out_of_range = true;
    assert(drv_pwm_adc_dma_init(clk.apb1_hz, 20U) == LOOPBACK_OK);
    assert(drv_pwm_adc_dma_run_steps(&rep, 50U) == LOOPBACK_ERR_OUT_OF_RANGE);

    /* Case 5 (Audit F6): PA0 tracking PA1 (1024/2048/3072 -> avg=2048!) MUST FAIL per-step PA0 window */
    reset_all_mocks();
    g_adc.pa0_tracks_pa1 = true;
    assert(drv_pwm_adc_dma_init(clk.apb1_hz, 20U) == LOOPBACK_OK);
    assert(drv_pwm_adc_dma_run_steps(&rep, 50U) == LOOPBACK_ERR_OUT_OF_RANGE);
    assert(rep.midref_pa0_steps[0] == rep.pwm_25_pa1_avg);
    assert(rep.midref_pa0_steps[2] == rep.pwm_75_pa1_avg);
    app_selftest_run(&clk, &opts, &sum);
    assert(sum.pwm_adc_dma == ST_FAIL);
    assert(strstr(g_uart_log, "PWM_ADC pa0=") != NULL);

    printf("[PASS] P0-4d ADC RSTCAL/CAL timeout propagation, DMA gating & per-step PA0 window\n");
}

/* ==================== P0-4e Tests: CAN1 rx_valid & Zero Stale Output ==================== */
static void test_p0_4e_can1_valid_and_timeouts(void)
{
    const bsp_clock_info_t clk = {72000000UL, 72000000UL, 36000000UL, 72000000UL, true, true};
    const selftest_options_t opts = {false, false, 0U, false};
    selftest_summary_t sum;

    /* Helper dirty sentinel to prove drv_can1_loopback_selftest overwrites before any early return */
    can_loopback_result_t dirty;
    dirty.rx_valid = true;
    dirty.loopback_payload_ok = true;
    dirty.target_bps_met = true;
    dirty.tx_std_id = 0x111U;
    dirty.rx_std_id = 0x7FFU;
    dirty.dlc = 8U;
    memset(dirty.rx_data, 0xDE, sizeof(dirty.rx_data));
    dirty.target_bps = 123U;
    dirty.configured_bps = 999999U;

    /* Case 1: Init timeout */
    reset_all_mocks();
    g_can.hang_init_enter = true;
    can_loopback_result_t res = dirty;
    assert(drv_can1_loopback_selftest(clk.apb1_hz, &res, 20U) == CAN_TEST_ERR_INIT_TIMEOUT);
    assert(!res.rx_valid && res.rx_std_id == 0U && res.dlc == 0U);

    /* Case 2: TX timeout */
    reset_all_mocks();
    CAN1->TSR &= ~CAN_TSR_TME0;
    res = dirty;
    assert(drv_can1_loopback_selftest(clk.apb1_hz, &res, 20U) == CAN_TEST_ERR_TX_TIMEOUT);
    assert(!res.rx_valid && res.rx_std_id == 0U && res.dlc == 0U);

    /* Case 3: RX timeout -> rx_valid=false & app_selftest logs rx=N/A (never stale id=0x...) */
    reset_all_mocks();
    g_can.hang_rx_empty = true;
    res = dirty;
    assert(drv_can1_loopback_selftest(clk.apb1_hz, &res, 20U) == CAN_TEST_ERR_RX_TIMEOUT);
    assert(!res.rx_valid && res.rx_std_id == 0U && res.dlc == 0U);

    app_selftest_run(&clk, &opts, &sum);
    assert(sum.can1_loopback == ST_FAIL);
    assert(strstr(g_uart_log, "CAN1_LOOPBACK st=3 rx=N/A FAIL") != NULL);
    assert(strstr(g_uart_log, "CAN1_LOOPBACK st=3 id=") == NULL);

    /* Case 4: RX payload mismatch -> CAN_TEST_ERR_MISMATCH */
    reset_all_mocks();
    g_can.corrupt_rx_payload = true;
    res = dirty;
    assert(drv_can1_loopback_selftest(clk.apb1_hz, &res, 20U) == CAN_TEST_ERR_MISMATCH);
    assert(res.rx_valid && res.rx_std_id == 0x321UL && res.dlc == 8U);

    /* Case 5: Normal loopback -> CAN_TEST_OK, exact ID/DLC/payload & UART log */
    reset_all_mocks();
    res = dirty;
    assert(drv_can1_loopback_selftest(clk.apb1_hz, &res, 20U) == CAN_TEST_OK);
    assert(res.rx_valid && res.rx_std_id == 0x321UL && res.dlc == 8U);
    static const uint8_t exp_bytes[8] = {0x11U, 0x22U, 0x33U, 0x44U, 0x55U, 0x66U, 0x77U, 0x88U};
    assert(memcmp(res.rx_data, exp_bytes, 8U) == 0);

    app_selftest_run(&clk, &opts, &sum);
    assert(sum.can1_loopback == ST_PASS);
    assert(strstr(g_uart_log, "CAN1_LOOPBACK st=0 id=0x321 dlc=8 PASS") != NULL);
    assert(strstr(
        g_uart_log,
        "CAN1_TIMING clk_verified=1 loop_data=OK cfg_bps=500000 target_bps=500000 actual_bus_bps=UNVERIFIED TARGET_MET"
    ) != NULL);

    /* Case 6 (S11 / Round-3 P1): 8 MHz & 4 MHz fallback clocks pass loopback payload but fail 500 kbps target! */
    const selftest_options_t all_on = {true, true, W25Q64_AUTHORIZED_TEST_SECTOR_ADDR, true};
    const bsp_clock_info_t clk_8m = {8000000UL, 8000000UL, 8000000UL, 8000000UL, false, true};
    reset_all_mocks();
    res = dirty;
    assert(drv_can1_loopback_selftest(clk_8m.apb1_hz, &res, 20U) == CAN_TEST_ERR_BITRATE_TARGET);
    assert(res.rx_valid && res.loopback_payload_ok && !res.target_bps_met);
    assert(res.configured_bps == 666666UL && res.target_bps == 500000UL);
    app_selftest_run(&clk_8m, &all_on, &sum);
    assert(sum.can1_loopback == ST_FAIL);
    assert(sum.overall == ST_FAIL);
    assert(strstr(g_uart_log, "CAN1_LOOPBACK st=5 id=0x321 dlc=8 FAIL") != NULL);
    assert(strstr(
        g_uart_log,
        "CAN1_TIMING clk_verified=1 loop_data=OK cfg_bps=666666 target_bps=500000 actual_bus_bps=UNVERIFIED DEGRADED_TARGET_UNMET"
    ) != NULL);
    assert(strstr(g_uart_log, "[SCHFIRM] SelfTest Overall=FAIL executed=6/6 blocked=0 skipped=0") != NULL);
    capture_uart("failed.txt");

    const bsp_clock_info_t clk_4m = {8000000UL, 8000000UL, 4000000UL, 8000000UL, false, true};
    reset_all_mocks();
    res = dirty;
    assert(drv_can1_loopback_selftest(clk_4m.apb1_hz, &res, 20U) == CAN_TEST_ERR_BITRATE_TARGET);
    assert(res.rx_valid && res.loopback_payload_ok && !res.target_bps_met);
    assert(res.configured_bps == 333333UL);
    app_selftest_run(&clk_4m, &all_on, &sum);
    assert(sum.can1_loopback == ST_FAIL && sum.overall == ST_FAIL);
    assert(strstr(g_uart_log, "cfg_bps=333333 target_bps=500000 actual_bus_bps=UNVERIFIED DEGRADED_TARGET_UNMET") != NULL);

    /* Case 7 (S11): Unverified clock blocks CAN bitrate sign-off even if nominal APB1 field says 36 MHz */
    const bsp_clock_info_t clk_unver = {72000000UL, 72000000UL, 36000000UL, 72000000UL, false, false};
    reset_all_mocks();
    app_selftest_run(&clk_unver, &all_on, &sum);
    assert(sum.can1_loopback == ST_BLOCKED && sum.overall == ST_BLOCKED);
    assert(strstr(g_uart_log, "CAN1_LOOPBACK st=0 id=0x321 dlc=8 BLOCKED") != NULL);
    assert(strstr(g_uart_log, "CLOCK_UNVERIFIED") != NULL);

    printf("[PASS] P0-4e & S11 CAN1 rx_valid guard, bitrate readback & degraded clock separation\n");
}

int main(void)
{
    test_p0_4a_flash_write_gates();
    test_p0_4b_i2c_recovery_and_validation();
    test_p0_4c_i2c_rm0008_sequence_and_timeout();
    test_p0_4d_adc_calibration_timeouts();
    test_p0_4e_can1_valid_and_timeouts();
    printf("ALL DOCK V2 HOST C DRIVER TESTS PASSED (5/5 groups)\n");
    return 0;
}
