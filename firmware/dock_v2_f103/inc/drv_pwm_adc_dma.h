#ifndef DRV_PWM_ADC_DMA_H
#define DRV_PWM_ADC_DMA_H

#include <stdbool.h>
#include <stdint.h>

typedef enum {
    LOOPBACK_OK = 0,
    LOOPBACK_ERR_TIMEOUT = 1,
    LOOPBACK_ERR_OUT_OF_RANGE = 2,
    LOOPBACK_ERR_RSTCAL_TIMEOUT = 3,
    LOOPBACK_ERR_CAL_TIMEOUT = 4,
    LOOPBACK_ERR_NOT_INIT = 5
} loopback_status_t;

typedef struct {
    uint16_t midref_pa0_avg;
    uint16_t midref_pa0_steps[3];
    uint16_t pwm_25_pa1_avg;
    uint16_t pwm_50_pa1_avg;
    uint16_t pwm_75_pa1_avg;
} pwm_adc_report_t;

loopback_status_t drv_pwm_adc_dma_init(uint32_t apb1_hz, uint32_t cal_timeout_ms);
loopback_status_t drv_pwm_adc_dma_run_steps(pwm_adc_report_t *out_report, uint32_t timeout_ms);

#endif /* DRV_PWM_ADC_DMA_H */
