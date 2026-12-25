/* GD32F303CCT6 (Cortex-M4, soft-ABI) native GigaDevice GD32F30x DFP SDK port for V7 Balance Car. */
#include "gd32f30x.h"
#include "v7_board.h"

uint32_t SystemCoreClock = 72000000U;

static uint32_t port_base(uint32_t port_id)
{
    if (port_id == V7_PORT_A) {
        return GPIOA;
    }
    if (port_id == V7_PORT_B) {
        return GPIOB;
    }
    return GPIOC;
}

static uint32_t timer_periph(uint32_t tim_id)
{
    switch (tim_id) {
    case V7_TIM_CTRL:
        return TIMER0;
    case V7_TIM_ENC1:
        return TIMER1;
    case V7_TIM_PWM:
        return TIMER2;
    default:
        return TIMER3;
    }
}

void v7_board_init_clocks_and_peripherals(void)
{
    /* 1. Configure 72 MHz CK_SYS from 8 MHz HXTAL * 9 (AHB=72 MHz, APB1=36 MHz, APB2=72 MHz). */
    rcu_osci_on(RCU_HXTAL);
    while (rcu_osci_stab_wait(RCU_HXTAL) != SUCCESS) {}
    rcu_ahb_clock_config(RCU_AHB_CKSYS_DIV1);
    rcu_apb1_clock_config(RCU_APB1_CKAHB_DIV2);
    rcu_apb2_clock_config(RCU_APB2_CKAHB_DIV1);
    rcu_pll_config(RCU_PLLSRC_HXTAL_IRC48M, RCU_PLL_MUL9);
    rcu_osci_on(RCU_PLL_CK);
    while (rcu_osci_stab_wait(RCU_PLL_CK) != SUCCESS) {}
    rcu_system_clock_source_config(RCU_CKSYSSRC_PLL);
    while (rcu_system_clock_source_get() != RCU_SCSS_PLL) {}

    /* 2. Enable peripheral clocks (AF, GPIOA/B/C, TIMER0-3, I2C0, USART0 diag, USART2 BT). */
    rcu_periph_clock_enable(RCU_AF);
    rcu_periph_clock_enable(RCU_GPIOA);
    rcu_periph_clock_enable(RCU_GPIOB);
    rcu_periph_clock_enable(RCU_GPIOC);
    rcu_periph_clock_enable(RCU_TIMER0);
    rcu_periph_clock_enable(RCU_TIMER1);
    rcu_periph_clock_enable(RCU_TIMER2);
    rcu_periph_clock_enable(RCU_TIMER3);
    rcu_periph_clock_enable(RCU_I2C0);
    rcu_periph_clock_enable(RCU_USART0);
    rcu_periph_clock_enable(RCU_USART2);

    /* 3. Remap I2C0 to PB8/PB9 while preserving SWD on PA13/PA14. */
    gpio_pin_remap_config(GPIO_SWJ_SWDPENABLE_REMAP, ENABLE);
    gpio_pin_remap_config(GPIO_I2C0_REMAP, ENABLE);

    /* 4. GPIO setup (safe brake LOW on PA4/PA5 before enabling outputs). */
    gpio_bit_reset(GPIOA, GPIO_PIN_4 | GPIO_PIN_5);
    gpio_bit_reset(GPIOB, GPIO_PIN_0 | GPIO_PIN_1);
    gpio_bit_reset(GPIOC, GPIO_PIN_13);

    gpio_init(GPIOA, GPIO_MODE_IN_FLOATING, GPIO_OSPEED_50MHZ, GPIO_PIN_0 | GPIO_PIN_1 | GPIO_PIN_10);
    gpio_init(GPIOA, GPIO_MODE_IPU, GPIO_OSPEED_50MHZ, GPIO_PIN_2 | GPIO_PIN_3);
    gpio_init(GPIOA, GPIO_MODE_OUT_PP, GPIO_OSPEED_2MHZ, GPIO_PIN_4 | GPIO_PIN_5);
    gpio_init(GPIOA, GPIO_MODE_AF_PP, GPIO_OSPEED_50MHZ, GPIO_PIN_6 | GPIO_PIN_7 | GPIO_PIN_9);

    gpio_init(GPIOB, GPIO_MODE_OUT_PP, GPIO_OSPEED_2MHZ, GPIO_PIN_0 | GPIO_PIN_1);
    gpio_init(GPIOB, GPIO_MODE_IPU, GPIO_OSPEED_50MHZ, GPIO_PIN_5);
    gpio_init(GPIOB, GPIO_MODE_IN_FLOATING, GPIO_OSPEED_50MHZ, GPIO_PIN_6 | GPIO_PIN_7 | GPIO_PIN_11);
    gpio_init(GPIOB, GPIO_MODE_AF_OD, GPIO_OSPEED_50MHZ, GPIO_PIN_8 | GPIO_PIN_9);
    gpio_init(GPIOB, GPIO_MODE_AF_PP, GPIO_OSPEED_50MHZ, GPIO_PIN_10);

    gpio_init(GPIOC, GPIO_MODE_OUT_PP, GPIO_OSPEED_2MHZ, GPIO_PIN_13);
    gpio_init(GPIOC, GPIO_MODE_IPU, GPIO_OSPEED_50MHZ, GPIO_PIN_14 | GPIO_PIN_15);

    /* 5. TIMER0 (= STM32 TIM1): 1 kHz (1 ms) control tick at 72 MHz (PSC=71, CAR=999). */
    timer_parameter_struct tp;
    timer_struct_para_init(&tp);
    tp.prescaler = 71U;
    tp.alignedmode = TIMER_COUNTER_EDGE;
    tp.counterdirection = TIMER_COUNTER_UP;
    tp.period = 999U;
    tp.clockdivision = TIMER_CKDIV_DIV1;
    tp.repetitioncounter = 0U;
    timer_init(TIMER0, &tp);
    timer_interrupt_flag_clear(TIMER0, TIMER_INT_FLAG_UP);

    /* 6. TIMER2 (= STM32 TIM3): 10 kHz PWM at 72 MHz (PSC=1, CAR=3599), CH0/CH1 PWM0 mode, initial pulse=3600. */
    tp.prescaler = 1U;
    tp.period = 3599U;
    timer_init(TIMER2, &tp);

    timer_oc_parameter_struct oc;
    timer_channel_output_struct_para_init(&oc);
    oc.outputstate = TIMER_CCX_ENABLE;
    oc.ocpolarity = TIMER_OC_POLARITY_HIGH;
    timer_channel_output_config(TIMER2, TIMER_CH_0, &oc);
    timer_channel_output_mode_config(TIMER2, TIMER_CH_0, TIMER_OC_MODE_PWM0);
    timer_channel_output_pulse_value_config(TIMER2, TIMER_CH_0, 3600U);

    timer_channel_output_config(TIMER2, TIMER_CH_1, &oc);
    timer_channel_output_mode_config(TIMER2, TIMER_CH_1, TIMER_OC_MODE_PWM0);
    timer_channel_output_pulse_value_config(TIMER2, TIMER_CH_1, 3600U);

    /* 7. TIMER1 & TIMER3 (= STM32 TIM2 & TIM4) quadrature encoders (mode 2, IC0 rising, IC1 falling). */
    tp.prescaler = 0U;
    tp.period = 65535U;
    timer_init(TIMER1, &tp);
    timer_quadrature_decoder_mode_config(TIMER1, TIMER_ENCODER_MODE2, TIMER_IC_POLARITY_RISING, TIMER_IC_POLARITY_FALLING);
    timer_counter_value_config(TIMER1, 0U);

    timer_init(TIMER3, &tp);
    timer_quadrature_decoder_mode_config(TIMER3, TIMER_ENCODER_MODE2, TIMER_IC_POLARITY_RISING, TIMER_IC_POLARITY_FALLING);
    timer_counter_value_config(TIMER3, 0U);

    /* 8. I2C0 400 kHz Fast mode (APB1=36 MHz). */
    i2c_clock_config(I2C0, 400000U, I2C_DTCY_2);
    i2c_enable(I2C0);

    /* 9. Diagnostic USART0 (PA9/PA10, 115200) separate from Bluetooth USART2 (PB10/PB11, 9600). */
    usart_baudrate_set(USART0, 115200U);
    usart_transmit_config(USART0, USART_TRANSMIT_ENABLE);
    usart_receive_config(USART0, USART_RECEIVE_ENABLE);
    usart_enable(USART0);

    usart_baudrate_set(USART2, 9600U);
    usart_transmit_config(USART2, USART_TRANSMIT_ENABLE);
    usart_receive_config(USART2, USART_RECEIVE_ENABLE);
    usart_enable(USART2);
}

void v7_board_tim_base_start_it(uint32_t tim_id)
{
    uint32_t t = timer_periph(tim_id);
    timer_interrupt_enable(t, TIMER_INT_UP);
    timer_enable(t);
    if (tim_id == V7_TIM_CTRL) {
        NVIC->ISER[0] = (1U << TIMER0_UP_IRQn);
    }
}

void v7_board_tim_pwm_start(uint32_t tim_id, uint32_t channel)
{
    uint32_t t = timer_periph(tim_id);
    if (channel == 1U) {
        timer_channel_output_state_config(t, TIMER_CH_0, TIMER_CCX_ENABLE);
    } else if (channel == 2U) {
        timer_channel_output_state_config(t, TIMER_CH_1, TIMER_CCX_ENABLE);
    }
    timer_enable(t);
}

void v7_board_tim_encoder_start(uint32_t tim_id)
{
    uint32_t t = timer_periph(tim_id);
    TIMER_CHCTL2(t) |= (TIMER_CHCTL2_CH0EN | TIMER_CHCTL2_CH1EN);
    timer_enable(t);
}

void v7_board_tim_set_compare(uint32_t tim_id, uint32_t channel, uint32_t compare)
{
    uint32_t t = timer_periph(tim_id);
    if (channel == 1U) {
        timer_channel_output_pulse_value_config(t, TIMER_CH_0, compare);
    } else if (channel == 2U) {
        timer_channel_output_pulse_value_config(t, TIMER_CH_1, compare);
    }
}

uint16_t v7_board_tim_get_counter(uint32_t tim_id)
{
    return (uint16_t)timer_counter_read(timer_periph(tim_id));
}

void v7_board_tim_set_counter(uint32_t tim_id, uint16_t value)
{
    timer_counter_value_config(timer_periph(tim_id), value);
}

void v7_board_tim_clear_ctrl_uif(void)
{
    timer_interrupt_flag_clear(TIMER0, TIMER_INT_FLAG_UP);
}

void v7_board_gpio_write(uint32_t port_id, uint16_t pin_mask, uint8_t set_high)
{
    gpio_bit_write(port_base(port_id), pin_mask, set_high ? SET : RESET);
}

uint8_t v7_board_gpio_read(uint32_t port_id, uint16_t pin_mask)
{
    return (gpio_input_bit_get(port_base(port_id), pin_mask) == SET) ? 1U : 0U;
}

void v7_board_gpio_toggle(uint32_t port_id, uint16_t pin_mask)
{
    uint32_t g = port_base(port_id);
    if (GPIO_OCTL(g) & pin_mask) {
        gpio_bit_reset(g, pin_mask);
    } else {
        gpio_bit_set(g, pin_mask);
    }
}

void v7_board_diag_uart_putc(uint8_t byte)
{
    while (usart_flag_get(USART0, USART_FLAG_TBE) == RESET) {}
    usart_data_transmit(USART0, byte);
}
