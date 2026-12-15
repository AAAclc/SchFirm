#ifndef BSP_DOCK_V2_H
#define BSP_DOCK_V2_H

#include <stdbool.h>
#include <stdint.h>

/*
 * SchFirm Carrier Dock V2 + STM32F103C8T6 (Blue Pill) Board Support Package.
 * Pin assignments verified directly from SchFirm_Carrier_Dock_V2.eprj3 (34 PCB parts, 124 pins):
 *   J_UART1 : PA9 (USART1_TX), PA10 (USART1_RX)
 *   U2 Flash: PA4 (SW CS#), PA5 (SPI1_SCK), PA6 (SPI1_MISO), PA7 (SPI1_MOSI) -> W25Q64JVSSIQ
 *   J_SHT30 : PB6 (I2C1_SCL, 4.7k R5), PB7 (I2C1_SDA, 4.7k R6)
 *   FaultInj: PB12 -> D1 (BAT54WS cathode) -> JP_FAULT -> R7(150R) -> PB7 (SDA)
 *   PWM-ADC : PB0 (TIM3_CH3) -> R10(10k)/C7(100nF) -> JP_PWM_ADC -> PA1 (ADC1_IN1)
 *   Mid-Ref : +3V3 -> R8(10k)/R9(10k)/C6(100nF) -> PA0 (ADC1_IN0)
 *   U3 CAN1 : PB8 (CAN_RX, remap1), PB9 (CAN_TX, remap1) -> SN65HVD230DR
 */

typedef struct {
    uint32_t sysclk_hz;
    uint32_t hclk_hz;
    uint32_t apb1_hz;
    uint32_t apb2_hz;
    bool hse_active;
    bool clock_verified;
} bsp_clock_info_t;

void bsp_init(bsp_clock_info_t *out_info);
uint32_t bsp_millis(void);
void bsp_delay_ms(uint32_t ms);
void bsp_delay_us(uint32_t us);

/* Software I2C fault injection control via PB12 -> D1 (BAT54WS) -> JP_FAULT -> SDA */
void bsp_i2c_fault_inject_assert(void);
void bsp_i2c_fault_inject_release(void);

#endif /* BSP_DOCK_V2_H */
