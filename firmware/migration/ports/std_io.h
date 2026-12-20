/* Only the verified common subset of ST and WCH StdPeriph calls. */
void pins_init(void)
{
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_GPIOA | RCC_APB2Periph_USART1, ENABLE);
    RCC_APB1PeriphClockCmd(RCC_APB1Periph_TIM2, ENABLE);
    GPIO_InitTypeDef pin = {GPIO_Pin_9, GPIO_Speed_10MHz, GPIO_Mode_AF_PP};
    GPIO_Init(GPIOA, &pin);
    USART_InitTypeDef uart;
    USART_StructInit(&uart);
    uart.USART_BaudRate = 115200;
    uart.USART_Mode = USART_Mode_Tx;
    USART_Init(USART1, &uart);
    USART_Cmd(USART1, ENABLE);
#if APP == 1
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_SPI1, ENABLE);
    GPIO_SetBits(GPIOA, GPIO_Pin_4);
    pin.GPIO_Pin = GPIO_Pin_4;
    pin.GPIO_Mode = GPIO_Mode_Out_PP;
    GPIO_Init(GPIOA, &pin);
    pin.GPIO_Pin = GPIO_Pin_5 | GPIO_Pin_7;
    pin.GPIO_Mode = GPIO_Mode_AF_PP;
    GPIO_Init(GPIOA, &pin);
    pin.GPIO_Pin = GPIO_Pin_6;
    pin.GPIO_Mode = GPIO_Mode_IN_FLOATING;
#else
    RCC_APB2PeriphClockCmd(RCC_APB2Periph_ADC1, ENABLE);
    pin.GPIO_Pin = APP == 2 ? GPIO_Pin_0 | GPIO_Pin_1 : GPIO_Pin_0;
    pin.GPIO_Mode = GPIO_Mode_AIN;
#endif
    GPIO_Init(GPIOA, &pin);
}

void flash_select(int active)
{
    if (active) GPIO_ResetBits(GPIOA, GPIO_Pin_4);
    else GPIO_SetBits(GPIOA, GPIO_Pin_4);
}

void reset_spi(void)
{
    RCC_APB2PeriphResetCmd(RCC_APB2Periph_SPI1, ENABLE);
    RCC_APB2PeriphResetCmd(RCC_APB2Periph_SPI1, DISABLE);
}

int tx_ready(void) { return USART_GetFlagStatus(USART1, USART_FLAG_TXE) != RESET; }
void send_byte(uint8_t b) { USART_SendData(USART1, b); }
