#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "mock_stm32f1xx.h"
#include "bsp_dock_v2.h"
#include "drv_can1.h"
#include "drv_i2c_sht30.h"

/*
 * Round-2 Audit Item C: Real bsp_dock_v2.c host register verification.
 * Directly links src/bsp_dock_v2.c + src/drv_i2c_sht30.c + src/drv_can1.c and checks
 * RCC->CR / RCC->CFGR registers against independent RM0008 APB1 calculation and downstream
 * I2C1->CCR / CAN1->BTR programming across all clock fallback & nominal scenarios.
 */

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

typedef struct {
    bool hse_ready;
    bool pll_ready;
    bool sws_switches_to_pll;
    bool lock_ppre1_div2;
    uint32_t last_systick_ticks;
} bsp_clk_sim_t;

static bsp_clk_sim_t g_sim;

static void reset_sim(bool hse_rdy, bool pll_rdy, bool sws_pll, bool lock_div2)
{
    memset(&g_mock_rcc, 0, sizeof(g_mock_rcc));
    memset(&g_mock_flash, 0, sizeof(g_mock_flash));
    memset(&g_mock_afio, 0, sizeof(g_mock_afio));
    memset(&g_mock_gpioa, 0, sizeof(g_mock_gpioa));
    memset(&g_mock_gpiob, 0, sizeof(g_mock_gpiob));
    memset(&g_mock_i2c1, 0, sizeof(g_mock_i2c1));
    memset(&g_mock_can1, 0, sizeof(g_mock_can1));
    SystemCoreClock = 8000000UL;
    CAN1->TSR = CAN_TSR_TME0;
    g_sim.hse_ready = hse_rdy;
    g_sim.pll_ready = pll_rdy;
    g_sim.sws_switches_to_pll = sws_pll;
    g_sim.lock_ppre1_div2 = lock_div2;
    g_sim.last_systick_ticks = 0U;
}

void mock_rcc_on_cr_write(void)
{
    if (((RCC->CR & RCC_CR_HSEON) != 0U) && g_sim.hse_ready) {
        RCC->CR |= RCC_CR_HSERDY;
    }
    if (((RCC->CR & RCC_CR_PLLON) != 0U) && g_sim.pll_ready) {
        RCC->CR |= RCC_CR_PLLRDY;
    } else if ((RCC->CR & RCC_CR_PLLON) == 0U) {
        RCC->CR &= ~RCC_CR_PLLRDY;
    }
}

void mock_rcc_on_cfgr_write(void)
{
    if (g_sim.lock_ppre1_div2) {
        /* Simulate a fault where PPRE1 stays forced at DIV2 even after restore attempt */
        RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_PPRE1) | RCC_CFGR_PPRE1_DIV2;
    }
    uint32_t sw = RCC->CFGR & RCC_CFGR_SW;
    if ((sw == RCC_CFGR_SW_PLL) && g_sim.sws_switches_to_pll) {
        RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SWS) | RCC_CFGR_SWS_PLL;
    } else if (sw == 0U) {
        RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SWS) | RCC_CFGR_SWS_HSI;
    }
}

uint32_t SysTick_Config(uint32_t ticks)
{
    g_sim.last_systick_ticks = ticks;
    return 0U;
}

/* Minimal hooks required by linked drv_i2c_sht30.c & drv_can1.c */
void mock_on_irq_change(bool disabled) { (void)disabled; }
void mock_uart1_on_tx(uint8_t byte) { (void)byte; }
void mock_spi1_cs(bool high) { (void)high; }
void mock_spi1_on_tx(uint8_t tx) { (void)tx; }
void mock_i2c_on_recovery_clock(uint8_t clock_num) { (void)clock_num; }
void mock_i2c_on_wait_flag(uint32_t flag) { (void)flag; }
void mock_i2c_on_cr1_action(uint32_t action) { (void)action; }
void mock_i2c_on_dr_write(uint8_t val) { (void)val; }
uint8_t mock_i2c_on_dr_read(void) { return 0U; }
void mock_adc_on_cal_poll(uint32_t flag) { (void)flag; }
void mock_adc_dma_on_start(volatile uint16_t *buf, uint32_t n, uint16_t ccr) { (void)buf; (void)n; (void)ccr; }

void mock_can1_on_mcr_write(void)
{
    if ((CAN1->MCR & CAN_MCR_INRQ) != 0U) {
        CAN1->MSR |= CAN_MSR_INAK;
    } else {
        CAN1->MSR &= ~CAN_MSR_INAK;
    }
}

void mock_can1_on_txrq(void)
{
    CAN1->sFIFOMailBox[0].RIR = CAN1->sTxMailBox[0].TIR & ~CAN_TI0R_TXRQ;
    CAN1->sFIFOMailBox[0].RDTR = CAN1->sTxMailBox[0].TDTR;
    CAN1->sFIFOMailBox[0].RDLR = CAN1->sTxMailBox[0].TDLR;
    CAN1->sFIFOMailBox[0].RDHR = CAN1->sTxMailBox[0].TDHR;
    CAN1->RF0R |= 1U;
}

/* Independent RM0008 / ST system_stm32f1xx.c APB1 register decoder */
static uint32_t independent_decode_apb1_hz(void)
{
    static const uint8_t ahb_shift[16] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 6, 7, 8, 9};
    static const uint8_t apb_shift[8] = {0, 0, 0, 0, 1, 2, 3, 4};
    uint32_t cfgr = RCC->CFGR;
    uint32_t sws = cfgr & RCC_CFGR_SWS;
    uint32_t sys = 8000000UL;
    if (sws == RCC_CFGR_SWS_PLL) {
        uint32_t pll_in = ((cfgr & RCC_CFGR_PLLSRC) != 0U)
            ? (((cfgr & RCC_CFGR_PLLXTPRE) != 0U) ? 4000000UL : 8000000UL)
            : 4000000UL;
        uint32_t mul = ((cfgr & RCC_CFGR_PLLMULL) >> RCC_CFGR_PLLMULL_Pos) + 2UL;
        sys = pll_in * mul;
    }
    uint32_t hclk = sys >> ahb_shift[(cfgr & RCC_CFGR_HPRE) >> RCC_CFGR_HPRE_Pos];
    return hclk >> apb_shift[(cfgr & RCC_CFGR_PPRE1) >> RCC_CFGR_PPRE1_Pos];
}

int main(void)
{
    bsp_clock_info_t info;
    can_loopback_result_t can_res;

    /* Case 1: HSE never ready -> HSI 8 MHz, PPRE1=DIV1, APB1=8 MHz; CAN BTR=0xC0180000 -> 666.67 kbps != 500 kbps */
    reset_sim(false, false, false, false);
    bsp_init(&info);
    assert(info.sysclk_hz == 8000000UL);
    assert(info.hclk_hz == 8000000UL);
    assert(info.apb1_hz == 8000000UL);
    assert(info.apb2_hz == 8000000UL);
    assert(!info.hse_active && info.clock_verified);
    assert(independent_decode_apb1_hz() == info.apb1_hz);
    drv_i2c1_init(info.apb1_hz);
    assert(I2C1->CR2 == 8UL && I2C1->CCR == 40UL && I2C1->TRISE == 9UL);
    assert(drv_can1_loopback_selftest(info.apb1_hz, &can_res, 50U) == CAN_TEST_ERR_BITRATE_TARGET);
    assert(CAN1->BTR == 0xC0180000UL);
    assert(can_res.rx_valid && can_res.loopback_payload_ok && !can_res.target_bps_met);
    assert(can_res.configured_bps == 666666UL && can_res.target_bps == 500000UL);

    /* Case 2: HSE ready, PLL timeout -> restores PPRE1=DIV1 & PLLON=0, register & reported APB1 BOTH 8 MHz */
    reset_sim(true, false, false, false);
    bsp_init(&info);
    assert((RCC->CR & RCC_CR_PLLON) == 0U);
    assert((RCC->CFGR & RCC_CFGR_PPRE1) == 0U);
    assert(info.sysclk_hz == 8000000UL && info.apb1_hz == 8000000UL);
    assert(!info.hse_active && info.clock_verified);
    assert(independent_decode_apb1_hz() == info.apb1_hz);

    /* Case 3: PLL ready, SWS stuck at HSI -> restores SW=HSI, PPRE1=DIV1, PLLON=0, APB1 BOTH 8 MHz */
    reset_sim(true, true, false, false);
    bsp_init(&info);
    assert((RCC->CR & RCC_CR_PLLON) == 0U);
    assert((RCC->CFGR & RCC_CFGR_PPRE1) == 0U);
    assert((RCC->CFGR & RCC_CFGR_SWS) == RCC_CFGR_SWS_HSI);
    assert(info.sysclk_hz == 8000000UL && info.apb1_hz == 8000000UL);
    assert(!info.hse_active && info.clock_verified);
    assert(independent_decode_apb1_hz() == info.apb1_hz);

    /* Case 4: Even if PPRE1 hardware stayed stuck at DIV2, reported apb1_hz MUST read 4 MHz from RCC->CFGR */
    reset_sim(true, false, false, true);
    bsp_init(&info);
    assert(independent_decode_apb1_hz() == 4000000UL);
    assert(info.apb1_hz == 4000000UL);
    drv_i2c1_init(info.apb1_hz);
    assert(I2C1->CR2 == 4UL && I2C1->CCR == 20UL && I2C1->TRISE == 5UL);
    assert(drv_can1_loopback_selftest(info.apb1_hz, &can_res, 50U) == CAN_TEST_ERR_BITRATE_TARGET);
    assert(CAN1->BTR == 0xC0180000UL);
    assert(can_res.rx_valid && can_res.loopback_payload_ok && !can_res.target_bps_met);
    assert(can_res.configured_bps == 333333UL);

    /* Case 5: Normal HSE + PLL 72 MHz -> HCLK=72 MHz, PPRE1=DIV2, APB1=36 MHz, CAN1 BRP=6 (500 kbps) */
    reset_sim(true, true, true, false);
    bsp_init(&info);
    assert(info.sysclk_hz == 72000000UL);
    assert(info.hclk_hz == 72000000UL);
    assert(info.apb1_hz == 36000000UL);
    assert(info.apb2_hz == 72000000UL);
    assert(info.hse_active && info.clock_verified);
    assert(independent_decode_apb1_hz() == 36000000UL);
    assert(SystemCoreClock == 72000000UL && g_sim.last_systick_ticks == 72000UL);
    drv_i2c1_init(info.apb1_hz);
    assert(I2C1->CR2 == 36UL && I2C1->CCR == 180UL && I2C1->TRISE == 37UL);
    assert(drv_can1_loopback_selftest(info.apb1_hz, &can_res, 50U) == CAN_TEST_OK);
    assert(CAN1->BTR == 0xC0180005UL); /* BRP reg = 6 - 1 = 5 -> 36 MHz / (6 * 12 TQ) = 500 kbps */
    assert(can_res.rx_valid && can_res.loopback_payload_ok && can_res.target_bps_met);
    assert(can_res.configured_bps == 500000UL && can_res.target_bps == 500000UL);

    printf("[PASS] Audit Item C: Real bsp_dock_v2.c RCC clock fallback, readback & downstream timing\n");
    return 0;
}
