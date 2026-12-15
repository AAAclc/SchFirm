#include "drv_uart1.h"
#include "bsp_dock_v2.h"
#ifdef SCHFIRM_HOST_TEST
#include "mock_stm32f1xx.h"
#else
#include "stm32f1xx.h"
#endif

void drv_uart1_init(uint32_t apb2_hz, uint32_t baudrate)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_USART1EN;

    /* PA9: USART1_TX AF push-pull 50 MHz; PA10: USART1_RX floating input */
    GPIOA->CRH &= ~(GPIO_CRH_MODE9 | GPIO_CRH_CNF9 | GPIO_CRH_MODE10 | GPIO_CRH_CNF10);
    GPIOA->CRH |= GPIO_CRH_MODE9 | GPIO_CRH_CNF9_1 | GPIO_CRH_CNF10_0;

    USART1->CR1 = 0U;
    USART1->BRR = (apb2_hz + (baudrate / 2U)) / baudrate;
    USART1->CR1 = USART_CR1_UE | USART_CR1_TE | USART_CR1_RE;
}

bool drv_uart1_write_byte(uint8_t byte, uint32_t timeout_ms)
{
    uint32_t start = bsp_millis();
    while ((USART1->SR & USART_SR_TXE) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return false;
        }
    }
    USART1->DR = byte;
#ifdef SCHFIRM_HOST_TEST
    mock_uart1_on_tx(byte);
#endif
    return true;
}

size_t drv_uart1_write_str(const char *str, uint32_t timeout_ms)
{
    size_t sent = 0U;
    if (str == NULL) {
        return 0U;
    }
    while (str[sent] != '\0') {
        if (!drv_uart1_write_byte((uint8_t)str[sent], timeout_ms)) {
            break;
        }
        sent++;
    }
    return sent;
}

void drv_uart1_write_u32_dec(uint32_t val)
{
    char buf[12];
    size_t idx = 0U;
    if (val == 0U) {
        (void)drv_uart1_write_byte((uint8_t)'0', 10U);
        return;
    }
    while ((val > 0U) && (idx < sizeof(buf))) {
        buf[idx++] = (char)('0' + (val % 10U));
        val /= 10U;
    }
    while (idx > 0U) {
        idx--;
        (void)drv_uart1_write_byte((uint8_t)buf[idx], 10U);
    }
}

void drv_uart1_write_i32_dec(int32_t val)
{
    if (val < 0) {
        (void)drv_uart1_write_byte((uint8_t)'-', 10U);
        drv_uart1_write_u32_dec((uint32_t)(-(val + 1)) + 1U);
    } else {
        drv_uart1_write_u32_dec((uint32_t)val);
    }
}

void drv_uart1_write_u32_hex(uint32_t val, uint8_t width)
{
    static const char hex[] = "0123456789ABCDEF";
    uint8_t shift = (width > 0U) ? (uint8_t)((width - 1U) * 4U) : 0U;
    for (uint8_t i = 0U; i < width; i++) {
        uint8_t nib = (uint8_t)((val >> shift) & 0x0FU);
        (void)drv_uart1_write_byte((uint8_t)hex[nib], 10U);
        if (shift >= 4U) {
            shift = (uint8_t)(shift - 4U);
        }
    }
}
