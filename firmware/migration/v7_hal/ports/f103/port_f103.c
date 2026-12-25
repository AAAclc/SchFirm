/* STM32F103C8T6 native CMSIS peripheral port for V7 Balance Car (72 MHz HSE x 9). */
#include "stm32f103xb.h"
#include "v7_board.h"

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

static void cfg_pin(GPIO_TypeDef *gpio, uint32_t pin_idx, uint32_t mode_cnf)
{
    if (pin_idx < 8U) {
        uint32_t shift = pin_idx * 4U;
        gpio->CRL = (gpio->CRL & ~(0xFU << shift)) | ((mode_cnf & 0xFU) << shift);
    } else {
        uint32_t shift = (pin_idx - 8U) * 4U;
        gpio->CRH = (gpio->CRH & ~(0xFU << shift)) | ((mode_cnf & 0xFU) << shift);
    }
}

void v7_board_init_clocks_and_peripherals(void)
{
    /* 1. Configure 72 MHz SYSCLK from 8 MHz HSE * 9 (AHB=/1 72 MHz, APB1=/2 36 MHz, APB2=/1 72 MHz). */
    RCC->CR |= RCC_CR_HSEON;
    while ((RCC->CR & RCC_CR_HSERDY) == 0U) {}
    FLASH->ACR = FLASH_ACR_PRFTBE | FLASH_ACR_LATENCY_2;
    RCC->CFGR = RCC_CFGR_PPRE1_DIV2 | RCC_CFGR_PLLSRC | RCC_CFGR_PLLMULL9;
    RCC->CR |= RCC_CR_PLLON;
    while ((RCC->CR & RCC_CR_PLLRDY) == 0U) {}
    RCC->CFGR = (RCC->CFGR & ~RCC_CFGR_SW) | RCC_CFGR_SW_PLL;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_PLL) {}

    /* 2. Enable peripheral clocks (AFIO, GPIOA/B/C, TIM1-4, I2C1, USART1 diag, USART3 BT). */
    RCC->APB2ENR |= RCC_APB2ENR_AFIOEN | RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN |
                    RCC_APB2ENR_IOPCEN | RCC_APB2ENR_TIM1EN | RCC_APB2ENR_USART1EN;
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN | RCC_APB1ENR_TIM3EN | RCC_APB1ENR_TIM4EN |
                    RCC_APB1ENR_I2C1EN | RCC_APB1ENR_USART3EN;

    /* 3. Remap I2C1 to PB8/PB9 while preserving SWD (PA13/PA14). */
    AFIO->MAPR = (AFIO->MAPR & ~AFIO_MAPR_SWJ_CFG) | AFIO_MAPR_SWJ_CFG_JTAGDISABLE | AFIO_MAPR_I2C1_REMAP;

    /* 4. GPIO configuration (safe brake LOW on PA4/PA5 before enabling outputs). */
    GPIOA->BRR = (1U << 4) | (1U << 5);
    GPIOB->BRR = (1U << 0) | (1U << 1);
    GPIOC->BRR = (1U << 13);

    /* PA0/PA1 TIM2 encoder inputs (floating 0x4), PA2/PA3 keys (IPU 0x8 + ODR=1),
     * PA4/PA5 M1BRK/M2BRK (OUT_PP 2MHz 0x2), PA6/PA7 TIM3 PWM (AF_PP 50MHz 0xB),
     * PA9 USART1 TX (AF_PP 50MHz 0xB), PA10 USART1 RX (floating 0x4). */
    cfg_pin(GPIOA, 0U, 0x4U);
    cfg_pin(GPIOA, 1U, 0x4U);
    cfg_pin(GPIOA, 2U, 0x8U);
    cfg_pin(GPIOA, 3U, 0x8U);
    GPIOA->BSRR = (1U << 2) | (1U << 3);
    cfg_pin(GPIOA, 4U, 0x2U);
    cfg_pin(GPIOA, 5U, 0x2U);
    cfg_pin(GPIOA, 6U, 0xBU);
    cfg_pin(GPIOA, 7U, 0xBU);
    cfg_pin(GPIOA, 9U, 0xBU);
    cfg_pin(GPIOA, 10U, 0x4U);

    /* PB0/PB1 M1Dir/M2Dir (OUT_PP 2MHz 0x2), PB5 KEY_OK (IPU 0x8 + ODR=1),
     * PB6/PB7 TIM4 encoder inputs (floating 0x4), PB8/PB9 I2C1 remapped (AF_OD 50MHz 0xF),
     * PB10 USART3 TX (AF_PP 50MHz 0xB), PB11 USART3 RX (floating 0x4). */
    cfg_pin(GPIOB, 0U, 0x2U);
    cfg_pin(GPIOB, 1U, 0x2U);
    cfg_pin(GPIOB, 5U, 0x8U);
    GPIOB->BSRR = (1U << 5);
    cfg_pin(GPIOB, 6U, 0x4U);
    cfg_pin(GPIOB, 7U, 0x4U);
    cfg_pin(GPIOB, 8U, 0xFU);
    cfg_pin(GPIOB, 9U, 0xFU);
    cfg_pin(GPIOB, 10U, 0xBU);
    cfg_pin(GPIOB, 11U, 0x4U);

    /* PC13 LED (OUT_PP 2MHz 0x2), PC14/PC15 keys (IPU 0x8 + ODR=1). */
    cfg_pin(GPIOC, 13U, 0x2U);
    cfg_pin(GPIOC, 14U, 0x8U);
    cfg_pin(GPIOC, 15U, 0x8U);
    GPIOC->BSRR = (1U << 14) | (1U << 15);

    /* 5. TIM1: 1 kHz (1 ms) control tick at 72 MHz (PSC=71, ARR=999). */
    TIM1->PSC = 71U;
    TIM1->ARR = 999U;
    TIM1->EGR = TIM_EGR_UG;
    TIM1->SR = 0U;

    /* 6. TIM3: 10 kHz PWM at 72 MHz (PSC=1, ARR=3599), CH1/CH2 PWM1 mode, initial CCR=3600 (stopped). */
    TIM3->PSC = 1U;
    TIM3->ARR = 3599U;
    TIM3->CCMR1 = (6U << 4) | TIM_CCMR1_OC1PE | (6U << 12) | TIM_CCMR1_OC2PE;
    TIM3->CCR1 = 3600U;
    TIM3->CCR2 = 3600U;
    TIM3->EGR = TIM_EGR_UG;

    /* 7. TIM2 & TIM4: quadrature encoder interfaces (IC1 rising, IC2 falling, TI12). */
    TIM2->ARR = 65535U;
    TIM2->SMCR = TIM_SMCR_SMS_0 | TIM_SMCR_SMS_1;
    TIM2->CCMR1 = TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0;
    TIM2->CCER = TIM_CCER_CC2P;
    TIM2->CNT = 0U;

    TIM4->ARR = 65535U;
    TIM4->SMCR = TIM_SMCR_SMS_0 | TIM_SMCR_SMS_1;
    TIM4->CCMR1 = TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0;
    TIM4->CCER = TIM_CCER_CC2P;
    TIM4->CNT = 0U;

    /* 8. I2C1 400 kHz Fast mode (APB1=36 MHz -> CCR=30 with DUTY=0, TRISE=12). */
    I2C1->CR2 = 36U;
    I2C1->CCR = I2C_CCR_FS | 30U;
    I2C1->TRISE = 12U;
    I2C1->CR1 = I2C_CR1_PE;

    /* 9. Diagnostic USART1 (PA9/PA10, 115200 @ 72 MHz -> BRR=625) separate from Bluetooth USART3 (PB10/PB11, 9600 @ 36 MHz -> BRR=3750). */
    USART1->BRR = 625U;
    USART1->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;
    USART3->BRR = 3750U;
    USART3->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;
}

void v7_board_tim_base_start_it(uint32_t tim_id)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    t->DIER |= TIM_DIER_UIE;
    t->CR1 |= TIM_CR1_CEN;
    if (tim_id == V7_TIM_CTRL) {
        NVIC->ISER[0] = (1U << TIM1_UP_IRQn);
    }
}

void v7_board_tim_pwm_start(uint32_t tim_id, uint32_t channel)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    if (channel == 1U) {
        t->CCER |= TIM_CCER_CC1E;
    } else if (channel == 2U) {
        t->CCER |= TIM_CCER_CC2E;
    }
    t->CR1 |= TIM_CR1_CEN;
}

void v7_board_tim_encoder_start(uint32_t tim_id)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    t->CCER |= TIM_CCER_CC1E | TIM_CCER_CC2E;
    t->CR1 |= TIM_CR1_CEN;
}

void v7_board_tim_set_compare(uint32_t tim_id, uint32_t channel, uint32_t compare)
{
    TIM_TypeDef *t = tim_ptr(tim_id);
    if (channel == 1U) {
        t->CCR1 = compare;
    } else if (channel == 2U) {
        t->CCR2 = compare;
    }
}

uint16_t v7_board_tim_get_counter(uint32_t tim_id)
{
    return (uint16_t)tim_ptr(tim_id)->CNT;
}

void v7_board_tim_set_counter(uint32_t tim_id, uint16_t value)
{
    tim_ptr(tim_id)->CNT = value;
}

void v7_board_tim_clear_ctrl_uif(void)
{
    TIM1->SR &= ~TIM_SR_UIF;
}

void v7_board_gpio_write(uint32_t port_id, uint16_t pin_mask, uint8_t set_high)
{
    GPIO_TypeDef *g = port_ptr(port_id);
    if (set_high) {
        g->BSRR = pin_mask;
    } else {
        g->BRR = pin_mask;
    }
}

uint8_t v7_board_gpio_read(uint32_t port_id, uint16_t pin_mask)
{
    return (port_ptr(port_id)->IDR & pin_mask) ? 1U : 0U;
}

void v7_board_gpio_toggle(uint32_t port_id, uint16_t pin_mask)
{
    GPIO_TypeDef *g = port_ptr(port_id);
    uint32_t odr = g->ODR;
    g->BSRR = ((odr & pin_mask) << 16U) | (~odr & pin_mask);
}

void v7_board_diag_uart_putc(uint8_t byte)
{
    while ((USART1->SR & USART_SR_TXE) == 0U) {}
    USART1->DR = byte;
}
