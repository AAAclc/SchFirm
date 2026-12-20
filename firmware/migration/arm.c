/* Minimal cold-reset startup. Only the one selected timer IRQ can be enabled. */
#include "board.h"
extern uint32_t _stack, _load, _data, _edata, _bss, _end;
extern int main(void);
extern void TIMER_HANDLER(void);

static void trap(void) { for (;;) {} }

void Reset_Handler(void)
{
    uint32_t *src = &_load;
    for (uint32_t *p = &_data; p < &_edata; ++p) *p = *src++;
    for (uint32_t *p = &_bss; p < &_end; ++p) *p = 0;
    SCB->VTOR = 0x08000000;
    main();
    trap();
}

__attribute__((section(".vectors"), used))
const uintptr_t vectors[16 + 96] = {
    [0] = (uintptr_t)&_stack, [1] = (uintptr_t)Reset_Handler,
    [2] = (uintptr_t)trap, [3] = (uintptr_t)trap,
#if APP == 3
    [16 + TIMER_IRQ] = (uintptr_t)TIMER_HANDLER,
#endif
};
