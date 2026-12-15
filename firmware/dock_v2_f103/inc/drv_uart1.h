#ifndef DRV_UART1_H
#define DRV_UART1_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

void drv_uart1_init(uint32_t apb2_hz, uint32_t baudrate);
bool drv_uart1_write_byte(uint8_t byte, uint32_t timeout_ms);
size_t drv_uart1_write_str(const char *str, uint32_t timeout_ms);
void drv_uart1_write_u32_dec(uint32_t val);
void drv_uart1_write_u32_hex(uint32_t val, uint8_t width);
void drv_uart1_write_i32_dec(int32_t val);

#endif /* DRV_UART1_H */
