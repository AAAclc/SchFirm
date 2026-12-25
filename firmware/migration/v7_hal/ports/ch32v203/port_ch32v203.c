/* CH32V203C8T6 (WeAct BluePill+ V1.1, RV32IMAC) native WCH EVT SDK port for V7 Balance Car. */
#include "ch32v20x.h"
#include "v7_board.h"

/* Called by startup_ch32v20x_D6.S before main(). */
void SystemInit(void)
{
    RCC_DeInit();
}

static GPIO_TypeDef *port_ptr(uint32_t port_id)
{
    if (port_id == V7_PORT_A) {
        return GPIOA;
    }
    if (port_id == V7_PORT_B) {
        return GPIOB;
    }
    return GPIOC;
}

static TIM_TypeDef *tim_ptr(uint32_t tim_id)
{
    switch (tim_id) {
    case V7_TIM_CTRL:
        return TIM1;
    case V7_TIM_ENC1:
        return TIM2;
    case V7_TIM_PWM:
        return TIM3;
    default:
        return TIM4;
    }
}

void v7_board_init_clocks_and_peripherals(void)
{
    /* 1. Configure 72 MHz SYSCLK from 8 MHz HSE * 9 (HCLK=72 MHz, PCLK1=36 MHz, PCLK2=72 MHz). */
    RCC_HSEConfig(RCC_HSE_ON);
    while (RCC_WaitForHSEStartUp() != READY) {}
    RCC_HCLKConfig(RCC_SYSCLK_Div1);
    RCC_PCLK1Config(RCC_HCLK_Div2);
    RCC_PCLK2Config(RCC_HCLK_Div1);
    RCC_PLLConfig(RCC_PLLSource_HSE_Div1, RCC_PLLMul_9);
    RCC_PLLCmd(ENABLE);
    while (RCC_GetFlagStatus(RCC_FLAG_PLLRDY) == RESET) {}
    RCC_SYSCLKConfig(RCC_SYSCLKSource_PLLCLK);
    while (RCC_GetSYSCLKSource() != 0x08U) {}

    /* 2. Enable peripheral clocks (AFIO, GPIOA/B/C, TIM1-4, I2C1, USART1 diag, USART3 BT). */
    RCC_APB2PeriphClockCmd(
        RCC_APB2Periph_AFIO | RCC_APB2Periph_GPIOA | RCC_APB2Periph_GPIOB |
            RCC_APB2Periph_GPIOC | RCC_APB2Periph_TIM1 | RCC_APB2Periph_USART1,
        ENABLE);
    RCC_APB1PeriphClockCmd(
        RCC_APB1Periph_TIM2 | RCC_APB1Periph_TIM3 | RCC_APB1Periph_TIM4 |
            RCC_APB1Periph_I2C1 | RCC_APB1Periph_USART3,
        ENABLE);

    /* 3. Remap I2C1 to PB8/PB9 (AFIO->PCFR1 bit 1). Preserves WCH SWD on PA13/PA14. */
    GPIO_PinRemapConfig(GPIO_Remap_I2C1, ENABLE);

    /* 4. GPIO setup (drive M1BRK/M2BRK LOW before configuring output mode). */
    GPIO_ResetBits(GPIOA, GPIO_Pin_4 | GPIO_Pin_5);
    GPIO_ResetBits(GPIOB, GPIO_Pin_0 | GPIO_Pin_1);
    GPIO_ResetBits(GPIOC, GPIO_Pin_13);

    GPIO_InitTypeDef gi = {0};
    gi.GPIO_Speed = GPIO_Speed_50MHz;

    gi.GPIO_Pin = GPIO_Pin_0 | GPIO_Pin_1 | GPIO_Pin_10;
    gi.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOA, &gi);

    gi.GPIO_Pin = GPIO_Pin_2 | GPIO_Pin_3;
    gi.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOA, &gi);

    gi.GPIO_Pin = GPIO_Pin_4 | GPIO_Pin_5;
    gi.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(GPIOA, &gi);

    gi.GPIO_Pin = GPIO_Pin_6 | GPIO_Pin_7 | GPIO_Pin_9;
    gi.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &gi);

    gi.GPIO_Pin = GPIO_Pin_0 | GPIO_Pin_1;
    gi.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(GPIOB, &gi);

    gi.GPIO_Pin = GPIO_Pin_5;
    gi.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOB, &gi);

    gi.GPIO_Pin = GPIO_Pin_6 | GPIO_Pin_7 | GPIO_Pin_11;
    gi.GPIO_Mode = GPIO_Mode_IN_FLOATING;
    GPIO_Init(GPIOB, &gi);

    gi.GPIO_Pin = GPIO_Pin_8 | GPIO_Pin_9;
    gi.GPIO_Mode = GPIO_Mode_AF_OD;
    GPIO_Init(GPIOB, &gi);

    gi.GPIO_Pin = GPIO_Pin_10;
    gi.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOB, &gi);

    gi.GPIO_Pin = GPIO_Pin_13;
    gi.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(GPIOC, &gi);

    gi.GPIO_Pin = GPIO_Pin_14 | GPIO_Pin_15;
    gi.GPIO_Mode = GPIO_Mode_IPU;
    GPIO_Init(GPIOC, &gi);

    /* 5. TIM1: 1 kHz (1 ms) control tick at 72 MHz (PSC=71, ARR=999). */
    TIM_TimeBaseInitTypeDef tb = {0};
    tb.TIM_Prescaler = 71U;
    tb.TIM_CounterMode = TIM_CounterMode_Up;
    tb.TIM_Period = 999U;
    tb.TIM_ClockDivision = TIM_CKD_DIV1;
    tb.TIM_RepetitionCounter = 0U;
    TIM_TimeBaseInit(TIM1, &tb);
    TIM_ClearITPendingBit(TIM1, TIM_IT_Update);

    /* 6. TIM3: 10 kHz PWM at 72 MHz (PSC=1, ARR=3599), CH1/CH2 PWM1 mode, initial CCR=3600 (stopped). */
    tb.TIM_Prescaler = 1U;
    tb.TIM_Period = 3599U;
    TIM_TimeBaseInit(TIM3, &tb);

    TIM_OCInitTypeDef oc = {0};
    oc.TIM_OCMode = TIM_OCMode_PWM1;
    oc.TIM_OutputState = TIM_OutputState_Enable;
    oc.TIM_Pulse = 3600U;
    oc.TIM_OCPolarity = TIM_OCPolarity_High;
    TIM_OC1Init(TIM3, &oc);
    TIM_OC2Init(TIM3, &oc);

    /* 7. TIM2 & TIM4 quadrature encoders (TI12, IC1 rising, IC2 falling). */
    tb.TIM_Prescaler = 0U;
    tb.TIM_Period = 65535U;
    TIM_TimeBaseInit(TIM2, &tb);
    TIM_EncoderInterfaceConfig(TIM2, TIM_EncoderMode_TI12, TIM_ICPolarity_Rising, TIM_ICPolarity_Falling);
    TIM_SetCounter(TIM2, 0U);

    TIM_TimeBaseInit(TIM4, &tb);
    TIM_EncoderInterfaceConfig(TIM4, TIM_EncoderMode_TI12, TIM_ICPolarity_Rising, TIM_ICPolarity_Falling);
    TIM_SetCounter(TIM4, 0U);

    /* 8. I2C1 400 kHz Fast mode (PCLK1=36 MHz -> CKCFGR=0x8000 | 30, RTR=12). */
    I2C1->CTLR2 = 36U;
    I2C1->CKCFGR = 0x8000U | 30U;
    I2C1->RTR = 12U;
    I2C1->CTLR1 = 1U;

    /* 9. Diagnostic USART1 (PA9/PA10, 115200) separate from Bluetooth USART3 (PB10/PB11, 9600). */
    USART_InitTypeDef ui = {0};
    ui.USART_BaudRate = 115200U;
    ui.USART_WordLength = USART_WordLength_8b;
    ui.USART_StopBits = USART_StopBits_1;
    ui.USART_Parity = USART_Parity_No;
    ui.USART_HardwareFlowControl = USART_HardwareFlowControl_None;
    ui.USART_Mode = USART_Mode_Tx | USART_Mode_Rx;
    USART_Init(USART1, &ui);
    USART_Cmd(USART1, ENABLE);

    ui.USART_BaudRate = 9600U;
    USART_Init(USART3, &ui);
    USART_Cmd(USART3, ENABLE);
}

void v7_board_tim_base_start_it(uint32_t tim_id)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    TIM_ITConfig(t, TIM_IT_Update, ENABLE);
    TIM_Cmd(t, ENABLE);
}

void v7_board_tim_pwm_start(uint32_t tim_id, uint32_t channel)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    if (channel == 1U) {
        t->CCER |= TIM_CC1E;
    } else if (channel == 2U) {
        t->CCER |= TIM_CC2E;
    }
    TIM_Cmd(t, ENABLE);
}

void v7_board_tim_encoder_start(uint32_t tim_id)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    t->CCER |= TIM_CC1E | TIM_CC2E;
    TIM_Cmd(t, ENABLE);
}

void v7_board_tim_set_compare(uint32_t tim_id, uint32_t channel, uint32_t compare)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    if (channel == 1U) {
        TIM_SetCompare1(t, (uint16_t)compare);
    } else if (channel == 2U) {
        TIM_SetCompare2(t, (uint16_t)compare);
    }
}

uint16_t v7_board_tim_get_counter(uint32_t tim_id)
{
    return TIM_GetCounter(tim_ptr(tim_id));
}

void v7_board_tim_set_counter(uint32_t tim_id, uint16_t value)
{
    TIM_SetCounter(tim_ptr(tim_id), value);
}

void v7_board_tim_clear_ctrl_uif(void)
{
    TIM_ClearITPendingBit(TIM1, TIM_IT_Update);
}

void v7_board_gpio_write(uint32_t port_id, uint16_t pin_mask, uint8_t set_high)
{
    GPIO_WriteBit(port_ptr(port_id), pin_mask, set_high ? Bit_SET : Bit_RESET);
}

uint8_t v7_board_gpio_read(uint32_t port_id, uint16_t pin_mask)
{
    return GPIO_ReadInputDataBit(port_ptr(port_id), pin_mask) ? 1U : 0U;
}

void v7_board_gpio_toggle(uint32_t port_id, uint16_t pin_mask)
{
    GPIO_TypeDef *g = port_ptr(port_id);
    /* Use WCH SDK helper so CH32V20x_D6 PC13..15 silicon-revision remap (MCU_Version) is honored. */
    if (GPIO_ReadOutputDataBit(g, pin_mask) != (uint8_t)Bit_RESET) {
        GPIO_ResetBits(g, pin_mask);
    } else {
        GPIO_SetBits(g, pin_mask);
    }
}

void v7_board_diag_uart_putc(uint8_t byte)
{
    while (USART_GetFlagStatus(USART1, USART_FLAG_TXE) == RESET) {}
    USART_SendData(USART1, byte);
}
