#pragma once
#include <stdbool.h>
#include <stdint.h>

/* Applications write bytes 2..6. The transport owns kind, sequence and XOR. */
void app_step(uint8_t frame[8]);
bool adc_sample(unsigned channel, uint16_t *sample);
bool flash_read(const uint8_t *tx, uint8_t *rx, unsigned n);
