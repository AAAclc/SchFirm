/* Integer controller. Emit a signed demand only, never drive an actuator. */
#include "app.h"

void app_step(uint8_t out[8])
{
    static int filtered;
    uint16_t raw;
    if (!adc_sample(0, &raw)) {
        filtered = 0;
        out[2] = 2;
        return;
    }
    filtered = (filtered + (int)raw - 2048) / 2;
    int command = filtered;
    if (filtered > 500 || filtered < -500) {
        command = filtered > 0 ? 500 : -500;
        out[2] = 1;
    }
    out[3] = (uint16_t)filtered;
    out[4] = (uint16_t)filtered >> 8;
    out[5] = (uint16_t)command;
    out[6] = (uint16_t)command >> 8;
}
