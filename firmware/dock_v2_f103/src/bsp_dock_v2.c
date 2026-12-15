#include <stddef.h>
#include "bsp_dock_v2.h"
#ifdef SCHFIRM_HOST_TEST
#include "mock_stm32f1xx.h"
#define CLOCK_WAIT_LIMIT 32UL
#else
#include "stm32f1xx.h"
#define CLOCK_WAIT_LIMIT 200000UL
#endif

#define BSP_HSI_HZ 8000000UL
#define BSP_HSE_HZ 8000000UL

static volatile uint32_t g_systick_ms = 0U;
static uint32_t g_sysclk_hz = BSP_HSI_HZ;

void SysTick_Handler(void);

void SysTick_Handler(void)
{
    g_systick_ms++;
}

static void restore_hsi_safe_defaults(void)
{
    /* Switch SYSCLK back to HSI (SW = 0b00) and wait bounded guard */
    RCC->CFGR &= ~RCC_CFGR_SW;
#ifdef SCHFIRM_HOST_TEST
    mock_rcc_on_cfgr_write();
#endif
    uint32_t guard = CLOCK_WAIT_LIMIT;
    while (((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) && (guard > 0U)) {
        guard--;
    }

    /* Disable PLL and restore 1:1 prescalers & 0 flash wait states for 8 MHz HSI */
    RCC->CR &= ~RCC_CR_PLLON;
    RCC->CFGR &= ~(RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2 | RCC_CFGR_ADCPRE);
#ifdef SCHFIRM_HOST_TEST
    mock_rcc_on_cfgr_write();
#endif
    FLASH->ACR &= ~FLASH_ACR_LATENCY;
}

static bool configure_hse_pll_72mhz(void)
{
    uint32_t guard = CLOCK_WAIT_LIMIT;

    RCC->CR |= RCC_CR_HSEON;
#ifdef SCHFIRM_HOST_TEST
    mock_rcc_on_cr_write();
#endif
    while (((RCC->CR & RCC_CR_HSERDY) == 0U) && (guard > 0U)) {
        guard--;
    }
    if (guard == 0U) {
        return false;
    }

    /* 2 wait states for 48 MHz < SYSCLK <= 72 MHz + prefetch buffer */
    FLASH->ACR &= ~FLASH_ACR_LATENCY;
    FLASH->ACR |= FLASH_ACR_PRFTBE | FLASH_ACR_LATENCY_2;

    /* HCLK = SYSCLK, APB2 = HCLK (72 MHz), APB1 = HCLK/2 (36 MHz), ADC = APB2/6 (12 MHz) */
    RCC->CFGR &= ~(RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2 | RCC_CFGR_ADCPRE);
    RCC->CFGR |= RCC_CFGR_HPRE_DIV1 | RCC_CFGR_PPRE1_DIV2 | RCC_CFGR_PPRE2_DIV1 | RCC_CFGR_ADCPRE_DIV6;

    /* PLL = HSE (8 MHz) * 9 = 72 MHz */
    RCC->CFGR &= ~(RCC_CFGR_PLLSRC | RCC_CFGR_PLLXTPRE | RCC_CFGR_PLLMULL);
    RCC->CFGR |= RCC_CFGR_PLLSRC | RCC_CFGR_PLLMULL9;
#ifdef SCHFIRM_HOST_TEST
    mock_rcc_on_cfgr_write();
#endif

    RCC->CR |= RCC_CR_PLLON;
#ifdef SCHFIRM_HOST_TEST
    mock_rcc_on_cr_write();
#endif
    guard = CLOCK_WAIT_LIMIT;
    while (((RCC->CR & RCC_CR_PLLRDY) == 0U) && (guard > 0U)) {
        guard--;
    }
    if (guard == 0U) {
        /* Audit Item C: Restore prescalers so APB1 does not remain silently divided by 2 */
        restore_hsi_safe_defaults();
        return false;
    }

    RCC->CFGR &= ~RCC_CFGR_SW;
    RCC->CFGR |= RCC_CFGR_SW_PLL;
#ifdef SCHFIRM_HOST_TEST
    mock_rcc_on_cfgr_write();
#endif
    guard = CLOCK_WAIT_LIMIT;
    while (((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) && (guard > 0U)) {
        guard--;
    }
    if (guard == 0U) {
        /* Audit Item C: Switch back to HSI and restore prescalers before deriving actual clocks */
        restore_hsi_safe_defaults();
        return false;
    }
    return true;
}

static void derive_actual_clocks_from_rcc(bool pll_requested_ok, bsp_clock_info_t *out)
{
    /* RM0008 Table 15 / ST system_stm32f1xx.c AHBPrescTable & APBPrescTable bit shifts */
    static const uint8_t ahb_shift[16] = {0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 1U, 2U, 3U, 4U, 6U, 7U, 8U, 9U};
    static const uint8_t apb_shift[8] = {0U, 0U, 0U, 0U, 1U, 2U, 3U, 4U};

    const uint32_t cfgr = RCC->CFGR;
    const uint32_t sws = cfgr & RCC_CFGR_SWS;
    uint32_t sysclk = BSP_HSI_HZ;
    bool sws_known = true;

    if (sws == RCC_CFGR_SWS_HSI) {
        sysclk = BSP_HSI_HZ;
    } else if (sws == RCC_CFGR_SWS_HSE) {
        sysclk = BSP_HSE_HZ;
    } else if (sws == RCC_CFGR_SWS_PLL) {
        uint32_t pll_in = BSP_HSI_HZ / 2UL;
        if ((cfgr & RCC_CFGR_PLLSRC) != 0U) {
            pll_in = ((cfgr & RCC_CFGR_PLLXTPRE) != 0U) ? (BSP_HSE_HZ / 2UL) : BSP_HSE_HZ;
        }
        uint32_t mul = ((cfgr & RCC_CFGR_PLLMULL) >> RCC_CFGR_PLLMULL_Pos) + 2UL;
        if (mul > 16UL) {
            mul = 16UL;
        }
        sysclk = pll_in * mul;
    } else {
        sws_known = false;
    }

    const uint32_t hpre_idx = (cfgr & RCC_CFGR_HPRE) >> RCC_CFGR_HPRE_Pos;
    const uint32_t ppre1_idx = (cfgr & RCC_CFGR_PPRE1) >> RCC_CFGR_PPRE1_Pos;
    const uint32_t ppre2_idx = (cfgr & RCC_CFGR_PPRE2) >> RCC_CFGR_PPRE2_Pos;

    const uint32_t hclk = sysclk >> ahb_shift[hpre_idx & 0x0FU];
    const uint32_t apb1 = hclk >> apb_shift[ppre1_idx & 0x07U];
    const uint32_t apb2 = hclk >> apb_shift[ppre2_idx & 0x07U];

    out->sysclk_hz = sysclk;
    out->hclk_hz = hclk;
    out->apb1_hz = apb1;
    out->apb2_hz = apb2;
    out->hse_active = (sws == RCC_CFGR_SWS_PLL) && ((cfgr & RCC_CFGR_PLLSRC) != 0U);
    out->clock_verified = sws_known &&
                          (pll_requested_ok ? (sws == RCC_CFGR_SWS_PLL) : (sws == RCC_CFGR_SWS_HSI));
}

void bsp_init(bsp_clock_info_t *out_info)
{
    bool pll_ok = configure_hse_pll_72mhz();
    bsp_clock_info_t actual = {0U, 0U, 0U, 0U, false, false};
    derive_actual_clocks_from_rcc(pll_ok, &actual);

    g_sysclk_hz = actual.sysclk_hz;
    if (out_info != NULL) {
        *out_info = actual;
    }

    SystemCoreClock = actual.hclk_hz;
    (void)SysTick_Config(actual.hclk_hz / 1000UL);

    /* Enable AFIO + GPIOA/B/C clocks */
    RCC->APB2ENR |= RCC_APB2ENR_AFIOEN | RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN | RCC_APB2ENR_IOPCEN;

    /* Preserve SWD (PA13/PA14), free JTAG pins, remap CAN1 to PB8/PB9 (CAN_REMAP = 0b10), keep I2C1/SPI1/USART1/TIM3 default */
    uint32_t mapr = AFIO->MAPR;
    mapr &= ~(AFIO_MAPR_SWJ_CFG | AFIO_MAPR_CAN_REMAP | AFIO_MAPR_I2C1_REMAP |
              AFIO_MAPR_SPI1_REMAP | AFIO_MAPR_USART1_REMAP | AFIO_MAPR_TIM3_REMAP);
    mapr |= AFIO_MAPR_SWJ_CFG_JTAGDISABLE | AFIO_MAPR_CAN_REMAP_REMAP2;
    AFIO->MAPR = mapr;

    /* PB12: Open-drain output released HIGH by default (D1 BAT54WS cathode -> JP_FAULT -> SDA) */
    GPIOB->BSRR = GPIO_BSRR_BS12;
    GPIOB->CRH &= ~(GPIO_CRH_MODE12 | GPIO_CRH_CNF12);
    GPIOB->CRH |= GPIO_CRH_MODE12_1 | GPIO_CRH_CNF12_0; /* 2 MHz open-drain */
}

uint32_t bsp_millis(void)
{
    return g_systick_ms;
}

void bsp_delay_ms(uint32_t ms)
{
    uint32_t start = bsp_millis();
    while ((bsp_millis() - start) < ms) {
        __NOP();
    }
}

void bsp_delay_us(uint32_t us)
{
    uint32_t loops = (g_sysclk_hz / 4000000UL) * us;
    if (loops == 0U) {
        loops = 1U;
    }
    while (loops > 0U) {
        __NOP();
        loops--;
    }
}

void bsp_i2c_fault_inject_assert(void)
{
    GPIOB->BSRR = GPIO_BSRR_BR12;
}

void bsp_i2c_fault_inject_release(void)
{
    GPIOB->BSRR = GPIO_BSRR_BS12;
}
