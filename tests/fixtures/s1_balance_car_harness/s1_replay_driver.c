#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

#include "task_main.h"

/* Hardware peripheral stubs referenced by task_main.c & Motor.c */
GPIO_TypeDef g_mock_gpioa = {"GPIOA", 0U};
GPIO_TypeDef g_mock_gpiob = {"GPIOB", 0U};
GPIO_TypeDef g_mock_gpioc = {"GPIOC", 0U};

TIM_HandleTypeDef htim1 = {1U, 0U, 0U};
TIM_HandleTypeDef htim2 = {2U, 0U, 0U};
TIM_HandleTypeDef htim3 = {3U, 0U, 0U};
TIM_HandleTypeDef htim4 = {4U, 0U, 0U};
I2C_HandleTypeDef hi2c1 = {1U};
UART_HandleTypeDef huart3 = {3U};

const Font font16x16 = {16U, 16U, NULL, 0U, NULL};

/* Globals owned by real APP/Src/task_main.c */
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
extern float set_turn;
extern int zhili_out;
extern int sudu_out;
extern int zhuan_out;
extern int PWM_OUT1;
extern int PWM_OUT2;

void HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim);

/* Motor write event recorder (captures every CCR + BRK + Dir update inside Motor.c) */
typedef struct {
    int motor;       /* 1 or 2 */
    uint32_t ccr;    /* TIM3 CCR1 or CCR2 written by __HAL_TIM_SET_COMPARE */
    int brk;         /* 0=brake, 1=release */
    int dir;         /* 0 or 1 */
} motor_write_event_t;

#define MAX_EVENTS 64
static motor_write_event_t g_events[MAX_EVENTS];
static int g_event_count = 0;
static int g_active_event_idx = -1;

static int16_t g_stub_enc1 = 0;
static int16_t g_stub_enc2 = 0;
static unsigned char g_stub_key = 0U;

static void clear_events(void)
{
    g_event_count = 0;
    g_active_event_idx = -1;
}

static void reset_control_state(void)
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
    g_stub_enc1 = 0;
    g_stub_enc2 = 0;
    g_stub_key = 0U;
    clear_events();
}

/* HAL & peripheral stub implementations */
HAL_StatusTypeDef HAL_TIM_Base_Start_IT(TIM_HandleTypeDef *htim)
{
    (void)htim;
    return HAL_OK;
}

HAL_StatusTypeDef HAL_TIM_PWM_Start(TIM_HandleTypeDef *htim, uint32_t channel)
{
    (void)htim;
    (void)channel;
    return HAL_OK;
}

void mock_tim_set_compare(TIM_HandleTypeDef *htim, uint32_t channel, uint32_t compare)
{
    if (channel == TIM_CHANNEL_1) {
        htim->ccr1 = compare;
    } else if (channel == TIM_CHANNEL_2) {
        htim->ccr2 = compare;
    }
    if (g_event_count < MAX_EVENTS) {
        g_active_event_idx = g_event_count++;
        g_events[g_active_event_idx].motor = (channel == TIM_CHANNEL_1) ? 1 : 2;
        g_events[g_active_event_idx].ccr = compare;
        g_events[g_active_event_idx].brk = -1;
        g_events[g_active_event_idx].dir = -1;
    }
}

void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state)
{
    if (state == GPIO_PIN_SET) {
        port->odr |= pin;
    } else {
        port->odr &= ~((uint32_t)pin);
    }
    if (g_active_event_idx >= 0) {
        motor_write_event_t *ev = &g_events[g_active_event_idx];
        if ((ev->motor == 1) && (port == M1BRK_GPIO_Port) && (pin == M1BRK_Pin)) {
            ev->brk = (int)state;
        } else if ((ev->motor == 1) && (port == M1Dir_GPIO_Port) && (pin == M1Dir_Pin)) {
            ev->dir = (int)state;
        } else if ((ev->motor == 2) && (port == M2BRK_GPIO_Port) && (pin == M2BRK_Pin)) {
            ev->brk = (int)state;
        } else if ((ev->motor == 2) && (port == M2Dir_GPIO_Port) && (pin == M2Dir_Pin)) {
            ev->dir = (int)state;
        }
    }
}

void HAL_GPIO_TogglePin(GPIO_TypeDef *port, uint16_t pin)
{
    port->odr ^= pin;
}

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
void Encoder_Init(void) {}
int16_t GetEncoder1_SpeedCountAndReset(void) { return g_stub_enc1; }
int16_t GetEncoder2_SpeedCountAndReset(void) { return g_stub_enc2; }
uint8_t MPU6050_Init(I2C_HandleTypeDef *i2cx) { (void)i2cx; return 0U; }
void MPU6050_Read_All(I2C_HandleTypeDef *i2cx, MPU6050_t *ds) { (void)i2cx; (void)ds; }
unsigned char Key_Read(void) { return g_stub_key; }

static void print_events_json(void)
{
    printf("[");
    for (int i = 0; i < g_event_count; i++) {
        if (i > 0) {
            printf(",");
        }
        printf("{\"motor\":%d,\"ccr\":%u,\"brk\":%d,\"dir\":%d}",
               g_events[i].motor, (unsigned)g_events[i].ccr, g_events[i].brk, g_events[i].dir);
    }
    printf("]");
}

int main(void)
{
    printf("{\n");

    /* ---------------- C1: Normal small tilt (pitch=-0.8, Gy=0, speed=0) ---------------- */
    reset_control_state();
    Switch = 1U;
    MM.KalmanAngleY = -0.8;
    MM.Gy = 0.0;
    HAL_TIM_PeriodElapsedCallback(&htim1);
    printf("  \"c1_normal\": {\"zhili_out\":%d,\"sudu_out\":%d,\"zhuan_out\":%d,\"pwm1\":%d,\"pwm2\":%d,\"switch_after\":%u,\"writes\":",
           zhili_out, sudu_out, zhuan_out, PWM_OUT1, PWM_OUT2, (unsigned)Switch);
    print_events_json();
    printf("},\n");

    /* ---------------- C2: Multi-tick encoder (every 4 ticks) + integral + pitch sign flip ---------------- */
    reset_control_state();
    Switch = 1U;
    MM.KalmanAngleY = -0.8;
    MM.Gy = 0.0;
    g_stub_enc1 = 10;
    g_stub_enc2 = 10;
    printf("  \"c2_multitick_and_flip\": [\n");
    for (int tick = 1; tick <= 7; tick++) {
        if (tick == 6) {
            /* Flip pitch symmetrically across CENTER_PITCH (-1.8): -0.8 -> -2.8 */
            MM.KalmanAngleY = -2.8;
            g_stub_enc1 = 0;
            g_stub_enc2 = 0;
            speed_1 = 0;
            speed_2 = 0;
            sudu.Error0 = 0.0f;
            sudu.ErrorInt = 0.0f;
        }
        clear_events();
        HAL_TIM_PeriodElapsedCallback(&htim1);
        printf("    {\"tick\":%d,\"pitch\":%.2f,\"speed_1\":%d,\"speed_2\":%d,\"sudu_err0\":%.4f,\"sudu_int\":%.4f,\"zhili_out\":%d,\"sudu_out\":%d,\"zhuan_out\":%d,\"pwm1\":%d,\"pwm2\":%d,\"writes\":",
               tick, MM.KalmanAngleY, (int)speed_1, (int)speed_2,
               (double)sudu.Error0, (double)sudu.ErrorInt,
               zhili_out, sudu_out, zhuan_out, PWM_OUT1, PWM_OUT2);
        print_events_json();
        printf("}%s\n", (tick < 7) ? "," : "");
    }
    printf("  ],\n");

    /* ---------------- C3: Direct clamp boundary test on Motor1_SetPWM & Motor2_SetPWM ---------------- */
    static const int16_t clamp_inputs[] = {0, 1499, -1499, 1500, -1500, 1501, -1501, 2500, -2500};
    const int n_clamp = (int)(sizeof(clamp_inputs) / sizeof(clamp_inputs[0]));
    printf("  \"c3_motor_clamp_direct\": [\n");
    for (int i = 0; i < n_clamp; i++) {
        clear_events();
        Motor1_SetPWM(clamp_inputs[i]);
        Motor2_SetPWM(clamp_inputs[i]);
        printf("    {\"input_pwm\":%d,\"writes\":", (int)clamp_inputs[i]);
        print_events_json();
        printf("}%s\n", (i + 1 < n_clamp) ? "," : "");
    }
    printf("  ],\n");

    /* ---------------- C4: Switch=0 stop + Key_Proc 20-tick re-enable ---------------- */
    reset_control_state();
    Switch = 0U;
    MM.KalmanAngleY = -0.8;
    clear_events();
    HAL_TIM_PeriodElapsedCallback(&htim1);
    printf("  \"c4_switch_off_and_reenable\": {\n");
    printf("    \"switch_off_tick\": {\"switch_after\":%u,\"writes\":", (unsigned)Switch);
    print_events_json();
    printf("},\n");

    /* Key_Proc runs every 20 calls (static counter i advances across tests, so poll up to 25 ticks until Switch flips) */
    g_stub_key = 1U;
    int flip_tick = -1;
    for (int t = 1; t <= 25; t++) {
        clear_events();
        HAL_TIM_PeriodElapsedCallback(&htim1);
        if (Switch == 1U) {
            flip_tick = t;
            break;
        }
    }
    g_stub_key = 0U;
    printf("    \"reenable_after_key1\": {\"flip_tick\":%d,\"switch_after\":%u,\"pwm1\":%d,\"pwm2\":%d,\"writes\":",
           flip_tick, (unsigned)Switch, PWM_OUT1, PWM_OUT2);
    print_events_json();
    printf("}\n  },\n");

    /* ---------------- C5: 15-deg safe edge vs >15-deg UB overwrite vs >=80-deg dead else-if ---------------- */
    printf("  \"c5_large_angle_boundaries\": {\n");

    /* Safe boundary: |13.2 - (-1.8)| == 15.0 <= 15.0 -> normal 2 writes */
    reset_control_state();
    Switch = 1U;
    MM.KalmanAngleY = 13.2;
    HAL_TIM_PeriodElapsedCallback(&htim1);
    printf("    \"safe_15deg_edge\": {\"pitch\":13.2,\"write_count\":%d,\"switch_after\":%u,\"zhili_out\":%d,\"pwm1\":%d,\"pwm2\":%d,\"writes\":",
           g_event_count, (unsigned)Switch, zhili_out, PWM_OUT1, PWM_OUT2);
    print_events_json();
    printf("},\n");

    /* Over 15 deg (25.0 deg, Switch=1): Sudu_PID writes 0,0 then valueless return -> Smart_Car_Task overwrites (4 writes total) */
    reset_control_state();
    Switch = 1U;
    sudu.ErrorInt = 123.0f;
    MM.KalmanAngleY = 25.0;
    HAL_TIM_PeriodElapsedCallback(&htim1);
    printf("    \"over_15deg_25\": {\"pitch\":25.0,\"write_count\":%d,\"switch_after\":%u,\"sudu_int_after\":%.1f,\"first_two_zero_brake\":%s,\"overwritten_after_zero\":%s,\"ub_observed_final_ccr1\":%u,\"ub_observed_final_ccr2\":%u},\n",
           g_event_count,
           (unsigned)Switch,
           (double)sudu.ErrorInt,
           (g_event_count >= 2 && g_events[0].ccr == 3600U && g_events[0].brk == 0 &&
            g_events[1].ccr == 3600U && g_events[1].brk == 0) ? "true" : "false",
           (g_event_count == 4 && g_events[2].motor == 1 && g_events[3].motor == 2) ? "true" : "false",
           (unsigned)((g_event_count >= 3) ? g_events[2].ccr : 0U),
           (unsigned)((g_event_count >= 4) ? g_events[3].ccr : 0U));

    /* Over 80 deg (85.0 deg, Switch=1): else if (>=80) NOT reached, Switch stays 1, 4 writes (0,0 then UB overwrite) */
    reset_control_state();
    Switch = 1U;
    MM.KalmanAngleY = 85.0;
    HAL_TIM_PeriodElapsedCallback(&htim1);
    printf("    \"over_80deg_85\": {\"pitch\":85.0,\"write_count\":%d,\"switch_after\":%u,\"else_if_80deg_skipped\":%s,\"first_two_zero_brake\":%s,\"overwritten_after_zero\":%s,\"ub_observed_final_ccr1\":%u,\"ub_observed_final_ccr2\":%u}\n",
           g_event_count,
           (unsigned)Switch,
           (Switch == 1U) ? "true" : "false",
           (g_event_count >= 2 && g_events[0].ccr == 3600U && g_events[0].brk == 0 &&
            g_events[1].ccr == 3600U && g_events[1].brk == 0) ? "true" : "false",
           (g_event_count == 4 && g_events[2].motor == 1 && g_events[3].motor == 2) ? "true" : "false",
           (unsigned)((g_event_count >= 3) ? g_events[2].ccr : 0U),
           (unsigned)((g_event_count >= 4) ? g_events[3].ccr : 0U));

    printf("  }\n}\n");
    return 0;
}
