#include <stddef.h>
#include "drv_pwm_adc_dma.h"
#include "bsp_dock_v2.h"
#ifdef SCHFIRM_HOST_TEST
#include "mock_stm32f1xx.h"
#else
#include "stm32f1xx.h"
#endif

#define PWM_ARR_MAX 999U
#define ADC_DMA_SAMPLES 16U

/* Static DMA target buffer (2 channels x 16 samples = 32 half-words) */
static volatile uint16_t g_adc_dma_buf[ADC_DMA_SAMPLES * 2U];
static bool g_adc_calibrated = false;

loopback_status_t drv_pwm_adc_dma_init(uint32_t apb1_hz, uint32_t cal_timeout_ms)
{
    g_adc_calibrated = false;

    RCC->AHBENR |= RCC_AHBENR_DMA1EN;
    RCC->APB1ENR |= RCC_APB1ENR_TIM3EN;
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN | RCC_APB2ENR_ADC1EN;

    /* PB0: TIM3_CH3 AF push-pull 50 MHz */
    GPIOB->CRL &= ~(GPIO_CRL_MODE0 | GPIO_CRL_CNF0);
    GPIOB->CRL |= GPIO_CRL_MODE0 | GPIO_CRL_CNF0_1;

    /* PA0 (ADC1_IN0) & PA1 (ADC1_IN1): Analog input (MODE=00, CNF=00) */
    GPIOA->CRL &= ~(GPIO_CRL_MODE0 | GPIO_CRL_CNF0 | GPIO_CRL_MODE1 | GPIO_CRL_CNF1);

    /* TIM3_CH3 PWM ~10 kHz (RC cutoff ~159 Hz -> >35 dB ripple attenuation) */
    uint32_t tim_clk = (apb1_hz < 72000000UL) ? (apb1_hz * 2UL) : apb1_hz;
    uint32_t psc = (tim_clk / (10000UL * (PWM_ARR_MAX + 1UL)));
    if (psc > 0U) {
        psc--;
    }
    TIM3->CR1 = 0U;
    TIM3->PSC = (uint16_t)psc;
    TIM3->ARR = PWM_ARR_MAX;
    TIM3->CCR3 = 0U;
    TIM3->CCMR2 &= ~(TIM_CCMR2_OC3M | TIM_CCMR2_OC3PE);
    TIM3->CCMR2 |= TIM_CCMR2_OC3M_2 | TIM_CCMR2_OC3M_1 | TIM_CCMR2_OC3PE;
    TIM3->CCER |= TIM_CCER_CC3E;
    TIM3->EGR = TIM_EGR_UG;
    TIM3->CR1 = TIM_CR1_ARPE | TIM_CR1_CEN;

    /* ADC1 2-channel scan (IN0 = PA0 mid-ref, IN1 = PA1 filtered PWM) + DMA */
    ADC1->CR1 = ADC_CR1_SCAN;
    ADC1->CR2 = ADC_CR2_ADON | ADC_CR2_DMA | ADC_CR2_CONT | ADC_CR2_EXTSEL | ADC_CR2_EXTTRIG;
    ADC1->SMPR2 = (5U << ADC_SMPR2_SMP0_Pos) | (5U << ADC_SMPR2_SMP1_Pos); /* 55.5 cycles */
    ADC1->SQR1 = (1U << ADC_SQR1_L_Pos); /* 2 conversions */
    ADC1->SQR3 = (0U << ADC_SQR3_SQ1_Pos) | (1U << ADC_SQR3_SQ2_Pos);

    /* P0-4d: Propagate RSTCAL / CAL timeout errors instead of silently continuing */
    ADC1->CR2 |= ADC_CR2_RSTCAL;
    uint32_t start = bsp_millis();
    while ((ADC1->CR2 & ADC_CR2_RSTCAL) != 0U) {
        if ((bsp_millis() - start) >= cal_timeout_ms) {
            return LOOPBACK_ERR_RSTCAL_TIMEOUT;
        }
#ifdef SCHFIRM_HOST_TEST
        mock_adc_on_cal_poll(ADC_CR2_RSTCAL);
#else
        __NOP();
#endif
    }

    ADC1->CR2 |= ADC_CR2_CAL;
    start = bsp_millis();
    while ((ADC1->CR2 & ADC_CR2_CAL) != 0U) {
        if ((bsp_millis() - start) >= cal_timeout_ms) {
            return LOOPBACK_ERR_CAL_TIMEOUT;
        }
#ifdef SCHFIRM_HOST_TEST
        mock_adc_on_cal_poll(ADC_CR2_CAL);
#else
        __NOP();
#endif
    }

    g_adc_calibrated = true;
    return LOOPBACK_OK;
}

static bool sample_adc_dma(uint16_t *out_pa0, uint16_t *out_pa1, uint32_t timeout_ms)
{
    DMA1_Channel1->CCR = 0U;
    DMA1->IFCR = DMA_IFCR_CGIF1;
    DMA1_Channel1->CPAR = (uintptr_t)&ADC1->DR;
    DMA1_Channel1->CMAR = (uintptr_t)g_adc_dma_buf;
    DMA1_Channel1->CNDTR = ADC_DMA_SAMPLES * 2U;
    DMA1_Channel1->CCR = DMA_CCR_MINC | DMA_CCR_MSIZE_0 | DMA_CCR_PSIZE_0 | DMA_CCR_EN;

    ADC1->CR2 |= ADC_CR2_ADON | ADC_CR2_SWSTART;
#ifdef SCHFIRM_HOST_TEST
    mock_adc_dma_on_start(g_adc_dma_buf, ADC_DMA_SAMPLES, TIM3->CCR3);
#endif

    uint32_t start = bsp_millis();
    while ((DMA1->ISR & DMA_ISR_TCIF1) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            DMA1_Channel1->CCR = 0U;
            return false;
        }
    }
    DMA1_Channel1->CCR = 0U;

    uint32_t sum0 = 0U;
    uint32_t sum1 = 0U;
    for (uint32_t i = 0U; i < ADC_DMA_SAMPLES; i++) {
        sum0 += g_adc_dma_buf[i * 2U];
        sum1 += g_adc_dma_buf[(i * 2U) + 1U];
    }
    *out_pa0 = (uint16_t)(sum0 / ADC_DMA_SAMPLES);
    *out_pa1 = (uint16_t)(sum1 / ADC_DMA_SAMPLES);
    return true;
}

loopback_status_t drv_pwm_adc_dma_run_steps(pwm_adc_report_t *out_report, uint32_t timeout_ms)
{
    static const uint16_t ccr_steps[3] = {250U, 500U, 750U};
    uint16_t pa0_samples[3] = {0U, 0U, 0U};
    uint16_t pa1_samples[3] = {0U, 0U, 0U};

    if (out_report == NULL) {
        return LOOPBACK_ERR_OUT_OF_RANGE;
    }
    out_report->midref_pa0_avg = 0U;
    out_report->midref_pa0_steps[0] = 0U;
    out_report->midref_pa0_steps[1] = 0U;
    out_report->midref_pa0_steps[2] = 0U;
    out_report->pwm_25_pa1_avg = 0U;
    out_report->pwm_50_pa1_avg = 0U;
    out_report->pwm_75_pa1_avg = 0U;

    if (!g_adc_calibrated) {
        return LOOPBACK_ERR_NOT_INIT;
    }

    for (uint8_t i = 0U; i < 3U; i++) {
        TIM3->CCR3 = ccr_steps[i];
        /* RC tau = 10 kOhm * 100 nF = 1 ms; wait 20 ms (>20 tau) for steady state */
        bsp_delay_ms(20U);
        if (!sample_adc_dma(&pa0_samples[i], &pa1_samples[i], timeout_ms)) {
            return LOOPBACK_ERR_TIMEOUT;
        }
    }

    out_report->midref_pa0_steps[0] = pa0_samples[0];
    out_report->midref_pa0_steps[1] = pa0_samples[1];
    out_report->midref_pa0_steps[2] = pa0_samples[2];
    out_report->midref_pa0_avg = (uint16_t)(((uint32_t)pa0_samples[0] + pa0_samples[1] + pa0_samples[2]) / 3U);
    out_report->pwm_25_pa1_avg = pa1_samples[0];
    out_report->pwm_50_pa1_avg = pa1_samples[1];
    out_report->pwm_75_pa1_avg = pa1_samples[2];

    /* Pre-defined acceptance window: EVERY PA0 step independently ~ 2048 +/- 250 (rejects PA0 tracking PA1);
     * PA1 strictly monotonic with +/- 250 LSB around 1024/2048/3072 */
    bool mid_steps_ok = true;
    for (uint8_t i = 0U; i < 3U; i++) {
        if ((pa0_samples[i] < 1798U) || (pa0_samples[i] > 2298U)) {
            mid_steps_ok = false;
        }
    }
    bool mid_ok = mid_steps_ok && (out_report->midref_pa0_avg >= 1798U) && (out_report->midref_pa0_avg <= 2298U);
    bool s25_ok = (pa1_samples[0] >= 774U) && (pa1_samples[0] <= 1274U);
    bool s50_ok = (pa1_samples[1] >= 1798U) && (pa1_samples[1] <= 2298U);
    bool s75_ok = (pa1_samples[2] >= 2822U) && (pa1_samples[2] <= 3322U);
    bool mono_ok = (pa1_samples[0] + 500U < pa1_samples[1]) && (pa1_samples[1] + 500U < pa1_samples[2]);

    return (mid_ok && s25_ok && s50_ok && s75_ok && mono_ok)
        ? LOOPBACK_OK
        : LOOPBACK_ERR_OUT_OF_RANGE;
}
