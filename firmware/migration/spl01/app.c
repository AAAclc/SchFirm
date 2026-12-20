/* Read-only identity and complemented byte at NOR address zero. */
#include "app.h"

void app_step(uint8_t out[8])
{
    const uint8_t id[] = {0x9f, 0xff, 0xff, 0xff};
    const uint8_t read[] = {0x03, 0, 0, 0, 0xff, 0xff};
    uint8_t rx[6];
    if (!flash_read(id, rx, sizeof id)) {
        out[2] = 3;
        return;
    }
    out[3] = rx[1];
    out[4] = rx[2];
    out[5] = rx[3];
    if (rx[1] != 0xef || rx[2] != 0x40 || rx[3] != 0x17) {
        out[2] = 1;
    } else if (!flash_read(read, rx, sizeof read)) {
        out[2] = 3;
    } else if ((rx[4] ^ rx[5]) != 0xff) {
        out[2] = 2;
    } else {
        out[6] = rx[4];
    }
}
