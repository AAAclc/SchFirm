/* Keep the three most recent complete pairs. Read out the oldest retained pair. */
#include "app.h"

typedef struct {
    uint16_t ms;
    uint8_t a, b;
} record_t;

void app_step(uint8_t out[8])
{
    static record_t log[3];
    static unsigned next, count;
    static uint16_t stamp;
    uint16_t a, b;
    if (adc_sample(0, &a) && adc_sample(1, &b)) {
        log[next] = (record_t){stamp, a >> 4, b >> 4};
        next = (next + 1) % 3;
        if (count < 3) {
            ++count;
        } else {
            out[2] = 0x80;
        }
    } else {
        out[2] = 0x40;
    }
    stamp += 20;
    out[2] |= count;
    if (count) {
        record_t old = log[count == 3 ? next : 0];
        out[3] = old.ms;
        out[4] = old.ms >> 8;
        out[5] = old.a;
        out[6] = old.b;
    }
}
