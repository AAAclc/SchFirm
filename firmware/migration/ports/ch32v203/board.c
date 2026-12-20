#include "board.h"
#include "../std_io.h"

/* The D6 startup calls this after initializing gp, SP, data, BSS and mtvec. */
void SystemInit(void)
{
    RCC_DeInit();
}
