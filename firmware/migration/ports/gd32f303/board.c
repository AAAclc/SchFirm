#include "board.h"

void pins_init(void)
{
    rcu_periph_clock_enable(RCU_GPIOA);
    rcu_periph_clock_enable(RCU_USART0);
    rcu_periph_clock_enable(RCU_TIMER1);
    gpio_init(GPIOA, GPIO_MODE_AF_PP, GPIO_OSPEED_10MHZ, GPIO_PIN_9);
    usart_baudrate_set(USART0, 115200);
    usart_transmit_config(USART0, USART_TRANSMIT_ENABLE);
    usart_enable(USART0);
#if APP == 1
    rcu_periph_clock_enable(RCU_SPI0);
    gpio_bit_set(GPIOA, GPIO_PIN_4);
    gpio_init(GPIOA, GPIO_MODE_OUT_PP, GPIO_OSPEED_10MHZ, GPIO_PIN_4);
    gpio_init(GPIOA, GPIO_MODE_AF_PP, GPIO_OSPEED_10MHZ, GPIO_PIN_5 | GPIO_PIN_7);
    gpio_init(GPIOA, GPIO_MODE_IN_FLOATING, GPIO_OSPEED_10MHZ, GPIO_PIN_6);
#else
    rcu_periph_clock_enable(RCU_ADC0);
    gpio_init(GPIOA, GPIO_MODE_AIN, GPIO_OSPEED_10MHZ,
              APP == 2 ? GPIO_PIN_0 | GPIO_PIN_1 : GPIO_PIN_0);
#endif
}

void flash_select(int active)
{
    if (active) gpio_bit_reset(GPIOA, GPIO_PIN_4);
    else gpio_bit_set(GPIOA, GPIO_PIN_4);
}

void reset_spi(void)
{
    rcu_periph_reset_enable(RCU_SPI0RST);
    rcu_periph_reset_disable(RCU_SPI0RST);
}

int tx_ready(void) { return usart_flag_get(USART0, USART_FLAG_TBE) != RESET; }
void send_byte(uint8_t b) { usart_data_transmit(USART0, b); }
