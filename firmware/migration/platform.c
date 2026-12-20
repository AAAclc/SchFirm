#include "app.h"
#include "board.h"

const char migration_id[] = MIGRATION_ID;

void pins_init(void);
void flash_select(int active);
void reset_spi(void);
int tx_ready(void);
void send_byte(uint8_t b);

/* Common bit positions checked in each device header. Poll counts are not ms. */
#define WAIT_FOR(condition, fail) do { \
    unsigned guard = 512; \
    while (!(condition)) if (--guard == 0) { fail; } \
} while (0)

#if APP == 1
static void init_spi(void)
{
    reset_spi();
    SPI_CFG = 0x354; /* full duplex master, mode 0, /8, software NSS high, enabled */
}

bool flash_read(const uint8_t *tx, uint8_t *rx, unsigned n)
{
    flash_select(1);
    for (unsigned i = 0; i < n; i++) {
        WAIT_FOR(SPI_FLAGS & 2, goto timeout);
        SPI_BYTE = tx[i];
        WAIT_FOR(SPI_FLAGS & 1, goto timeout);
        rx[i] = SPI_BYTE;
    }
    WAIT_FOR(!(SPI_FLAGS & 128), goto timeout);
    flash_select(0);
    return true;
timeout:
    flash_select(0);
    init_spi();
    return false;
}
#else
static bool adc_ready;
static bool init_adc(void)
{
    ADC_CFG = 0;
    ADC_TIME = 0x3f; /* long sampling window on channels 0 and 1 */
    ADC_CFG = 1;
    for (volatile unsigned i = 0; i < 200; i++) {}
    ADC_CFG |= 8;
    WAIT_FOR(!(ADC_CFG & 8), return false);
    ADC_CFG |= 4;
    WAIT_FOR(!(ADC_CFG & 4), return false);
    return true;
}

bool adc_sample(unsigned channel, uint16_t *sample)
{
    if (!adc_ready && !(adc_ready = init_adc())) return false;
    ADC_INPUT = channel;
    ADC_FLAGS = 0;
    ADC_CFG |= 0x5e0000U; /* regular group software trigger */
    WAIT_FOR(ADC_FLAGS & 2, goto timeout);
    *sample = ADC_VALUE & 4095;
    return true;
timeout:
    ADC_CFG = 0;
    adc_ready = false;
    return false;
}
#endif

/* An expired TX wait drops the remainder. A partial frame can reach the wire. */
volatile uint32_t tx_faults;
__attribute__((noinline)) void cycle(void)
{
    static uint8_t seq;
    uint8_t frame[8] = {0xa0 + APP, seq++};
    app_step(frame);
    for (unsigned i = 0; i < 7; i++) frame[7] ^= frame[i];
    for (unsigned i = 0; i < sizeof frame; i++) {
        WAIT_FOR(tx_ready(), tx_faults++; return);
        send_byte(frame[i]);
    }
}

#if APP == 3
#ifdef __riscv
__attribute__((interrupt("machine")))
#endif
void TIMER_HANDLER(void)
{
    TIMER_FLAGS = 0;
    cycle();
}
#endif

__attribute__((noinline)) void configure(void)
{
    pins_init();
#if APP == 1
    init_spi();
#else
    adc_ready = init_adc();
#endif
    COUNT_DIV = 7999; /* internal 8 MHz, both APB prescalers at reset */
    PERIOD = APP == 1 ? 99 : APP == 2 ? 19 : 9;
    RELOAD = 1;
    TIMER_FLAGS = 0;
#if APP == 3
    IRQ_ENABLE = 1;
    NVIC_EnableIRQ(TIMER_IRQ);
#endif
    TIMER_RUN = 1;
}

int main(void)
{
    configure();
    for (;;) {
#if APP != 3
        if (TIMER_FLAGS & 1) {
            TIMER_FLAGS = 0;
            cycle();
        }
#endif
    }
}
