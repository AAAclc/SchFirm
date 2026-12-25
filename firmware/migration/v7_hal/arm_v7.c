/* Minimal Arm Cortex-M3/M4 startup for V7 HAL cross-target builds (slot 41 = TIM1/TIMER0 UP IRQ). */
#include <stdint.h>
#include "v7_board.h"

extern uint32_t _stack, _load, _data, _edata, _bss, _end;
extern int main(void);
extern void V7_TIM_IRQ_HANDLER(void);

static void trap(void)
{
    for (;;) {}
}

void Reset_Handler(void)
{
    uint32_t *src = &_load;
    for (uint32_t *p = &_data; p < &_edata; ++p) {
        *p = *src++;
    }
    for (uint32_t *p = &_bss; p < &_end; ++p) {
        *p = 0U;
    }
    *(volatile uint32_t *)0xE000ED08U = 0x08000000U; /* SCB->VTOR */
    main();
    trap();
}

__attribute__((section(".vectors"), used))
const uintptr_t vectors[16 + 96] = {
    [0] = (uintptr_t)&_stack,
    [1] = (uintptr_t)Reset_Handler,
    [2] = (uintptr_t)trap,
    [3] = (uintptr_t)trap,
    [16 + 25] = (uintptr_t)V7_TIM_IRQ_HANDLER,
};
