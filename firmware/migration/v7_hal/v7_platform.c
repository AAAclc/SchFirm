/* Board-agnostic V7 HAL control platform bridge.
 * Links unmodified APP/Src/task_main.c, Lib/Src/Motor.c, Lib/Src/Encoder.c, Lib/Src/zyf_key.c,
 * and Lib/Src/zyf_pid.c against each target MCU's native peripheral port.
 */
#include <stddef.h>
#include <stdint.h>

#include "task_main.h"

const char v7_migration_id[] = V7_MIGRATION_ID;
const uint32_t v7_mm_offsets[3] = {
    (uint32_t)offsetof(MPU6050_t, KalmanAngleY),
    (uint32_t)offsetof(MPU6050_t, Gy),
    (uint32_t)offsetof(MPU6050_t, KalmanAngleZ),
};

GPIO_TypeDef v7_gpioa_handle = {V7_PORT_A};
GPIO_TypeDef v7_gpiob_handle = {V7_PORT_B};
GPIO_TypeDef v7_gpioc_handle = {V7_PORT_C};

TIM_HandleTypeDef htim1 = {V7_TIM_CTRL};
TIM_HandleTypeDef htim2 = {V7_TIM_ENC1};
TIM_HandleTypeDef htim3 = {V7_TIM_PWM};
TIM_HandleTypeDef htim4 = {V7_TIM_ENC2};
I2C_HandleTypeDef hi2c1 = {1U};
UART_HandleTypeDef huart3 = {3U};

const Font font16x16 = {16U, 16U, NULL, 0U, NULL};

/* Globals owned by unmodified upstream APP/Src/task_main.c */
extern uint16_t count;
extern MPU6050_t MM;
extern uint8_t Switch;
extern uint16_t Encoder_count;
extern int16_t speed_1;
extern int16_t location_1;
extern int16_t speed_2;
extern int16_t location_2;
extern PID_t zhili;
extern PID_t sudu;
extern PID_t zhuan;
extern int Movement;
extern int zhili_out;
extern int sudu_out;
extern int zhuan_out;
extern int PWM_OUT1;
extern int PWM_OUT2;

extern void main_task_init(void);
void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim);

/* Minimal IEEE-754 double fabs & freestanding helpers for -nostdlib builds across ARM and RV32. */
double fabs(double x)
{
    union {
        double d;
        uint64_t u;
    } v;
    v.d = x;
    v.u &= 0x7FFFFFFFFFFFFFFFULL;
    return v.d;
}

__attribute__((optimize("no-tree-loop-distribute-patterns")))
void *memset(void *dst, int c, size_t n)
{
    volatile uint8_t *p = (volatile uint8_t *)dst;
    for (size_t i = 0U; i < n; ++i) {
        p[i] = (uint8_t)c;
    }
    return dst;
}

__attribute__((optimize("no-tree-loop-distribute-patterns")))
void *memcpy(void *dst, const void *src, size_t n)
{
    volatile uint8_t *d = (volatile uint8_t *)dst;
    const volatile uint8_t *s = (const volatile uint8_t *)src;
    for (size_t i = 0U; i < n; ++i) {
        d[i] = s[i];
    }
    return dst;
}

int sprintf(char *buf, const char *fmt, ...)
{
    (void)fmt;
    buf[0] = '\0';
    return 0;
}

/* HAL bridge implementations forwarding directly to native target SDK ports. */
HAL_StatusTypeDef HAL_TIM_Base_Start_IT(TIM_HandleTypeDef *htim)
{
    if (htim == NULL) {
        return HAL_ERROR;
    }
    v7_board_tim_base_start_it(htim->tim_id);
    return HAL_OK;
}

HAL_StatusTypeDef HAL_TIM_PWM_Start(TIM_HandleTypeDef *htim, uint32_t channel)
{
    if (htim == NULL) {
        return HAL_ERROR;
    }
    v7_board_tim_pwm_start(htim->tim_id, channel);
    return HAL_OK;
}

HAL_StatusTypeDef HAL_TIM_Encoder_Start(TIM_HandleTypeDef *htim, uint32_t channel)
{
    (void)channel;
    if (htim == NULL) {
        return HAL_ERROR;
    }
    v7_board_tim_encoder_start(htim->tim_id);
    return HAL_OK;
}

void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state)
{
    if (port != NULL) {
        v7_board_gpio_write(port->port_id, pin, (state == GPIO_PIN_SET) ? 1U : 0U);
    }
}

GPIO_PinState HAL_GPIO_ReadPin(GPIO_TypeDef *port, uint16_t pin)
{
    if (port == NULL) {
        return GPIO_PIN_RESET;
    }
    return v7_board_gpio_read(port->port_id, pin) ? GPIO_PIN_SET : GPIO_PIN_RESET;
}

void HAL_GPIO_TogglePin(GPIO_TypeDef *port, uint16_t pin)
{
    if (port != NULL) {
        v7_board_gpio_toggle(port->port_id, pin);
    }
}

/* Display and I2C sensor board hooks (control ticks read MM populated by sensor acquisition). */
void OLED_Init(void) {}
void OLED_NewFrame(void) {}
void OLED_ShowFrame(void) {}
void OLED_PrintString(uint8_t x, uint8_t y, char *str, const Font *font, OLED_ColorMode color)
{
    (void)x;
    (void)y;
    (void)str;
    (void)font;
    (void)color;
}

uint8_t MPU6050_Init(I2C_HandleTypeDef *i2cx)
{
    (void)i2cx;
    return 0U;
}

void MPU6050_Read_All(I2C_HandleTypeDef *i2cx, MPU6050_t *ds)
{
    (void)i2cx;
    (void)ds;
}

/* Stable control and replay entry points. */
__attribute__((noinline, used)) void v7_configure(void)
{
    v7_board_init_clocks_and_peripherals();
    main_task_init();
}

__attribute__((noinline, used)) void v7_reset_state(void)
{
    count = 0U;
    memset(&MM, 0, sizeof(MM));
    Switch = 0U;
    Encoder_count = 0U;
    speed_1 = 0;
    location_1 = 0;
    speed_2 = 0;
    location_2 = 0;
    Movement = 0;
    zhili.Actual = 0.0f;
    zhili.Error0 = 0.0f;
    zhili.Error1 = 0.0f;
    zhili.ErrorInt = 0.0f;
    zhili.Out = 0.0f;
    sudu.Actual = 0.0f;
    sudu.Error0 = 0.0f;
    sudu.Error1 = 0.0f;
    sudu.ErrorInt = 0.0f;
    sudu.Out = 0.0f;
    zhuan.Actual = 0.0f;
    zhuan.Error0 = 0.0f;
    zhuan.Error1 = 0.0f;
    zhuan.ErrorInt = 0.0f;
    zhuan.Out = 0.0f;
    zhili_out = 0;
    sudu_out = 0;
    zhuan_out = 0;
    PWM_OUT1 = 0;
    PWM_OUT2 = 0;
    v7_board_tim_set_counter(V7_TIM_ENC1, 0U);
    v7_board_tim_set_counter(V7_TIM_ENC2, 0U);
}

__attribute__((noinline, used)) void v7_tick(void)
{
    v7_board_tim_clear_ctrl_uif();
    HAL_TIM_PeriodElapsedCallback(&htim1);
}

__attribute__((noinline, used)) void v7_motor_direct(int32_t pwm)
{
    Motor1_SetPWM((int16_t)pwm);
    Motor2_SetPWM((int16_t)pwm);
}

#ifdef __riscv
__attribute__((interrupt("machine"), used))
#else
__attribute__((used))
#endif
void V7_TIM_IRQ_HANDLER(void)
{
    v7_tick();
}

int main(void)
{
    v7_configure();
    for (;;) {}
}
