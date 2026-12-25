#ifndef V7_BOARD_H
#define V7_BOARD_H

#include <stdint.h>

/* Logical port IDs independent of vendor GPIO peripheral types. */
#define V7_PORT_A 0U
#define V7_PORT_B 1U
#define V7_PORT_C 2U

/* Logical timer IDs mapped onto native TIM1-4 (F103/CH32V203) or TIMER0-3 (GD32F303). */
#define V7_TIM_CTRL 1U
#define V7_TIM_ENC1 2U
#define V7_TIM_PWM  3U
#define V7_TIM_ENC2 4U

#if defined(V7_BOARD_GD32F303)
#define V7_TIM_IRQ_HANDLER TIMER0_UP_IRQHandler
#else
#define V7_TIM_IRQ_HANDLER TIM1_UP_IRQHandler
#endif

void v7_board_init_clocks_and_peripherals(void);
void v7_board_tim_base_start_it(uint32_t tim_id);
void v7_board_tim_pwm_start(uint32_t tim_id, uint32_t channel);
void v7_board_tim_encoder_start(uint32_t tim_id);
void v7_board_tim_set_compare(uint32_t tim_id, uint32_t channel, uint32_t compare);
uint16_t v7_board_tim_get_counter(uint32_t tim_id);
void v7_board_tim_set_counter(uint32_t tim_id, uint16_t value);
void v7_board_tim_clear_ctrl_uif(void);

void v7_board_gpio_write(uint32_t port_id, uint16_t pin_mask, uint8_t set_high);
uint8_t v7_board_gpio_read(uint32_t port_id, uint16_t pin_mask);
void v7_board_gpio_toggle(uint32_t port_id, uint16_t pin_mask);

void v7_board_diag_uart_putc(uint8_t byte);

#endif /* V7_BOARD_H */
