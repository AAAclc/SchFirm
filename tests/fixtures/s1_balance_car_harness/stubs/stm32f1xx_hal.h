#ifndef __STM32F1XX_HAL_H
#define __STM32F1XX_HAL_H

#include <stdint.h>

#ifndef __weak
#define __weak __attribute__((weak))
#endif

typedef enum {
    HAL_OK = 0,
    HAL_ERROR = 1
} HAL_StatusTypeDef;

typedef enum {
    GPIO_PIN_RESET = 0,
    GPIO_PIN_SET = 1
} GPIO_PinState;

typedef struct {
    const char *name;
    uint32_t odr;
} GPIO_TypeDef;

typedef struct {
    uint32_t id;
    uint32_t ccr1;
    uint32_t ccr2;
} TIM_HandleTypeDef;

typedef struct {
    uint32_t id;
} I2C_HandleTypeDef;

typedef struct {
    uint32_t id;
} UART_HandleTypeDef;

#define TIM_CHANNEL_1 1U
#define TIM_CHANNEL_2 2U

HAL_StatusTypeDef HAL_TIM_Base_Start_IT(TIM_HandleTypeDef *htim);
HAL_StatusTypeDef HAL_TIM_PWM_Start(TIM_HandleTypeDef *htim, uint32_t channel);
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state);
void HAL_GPIO_TogglePin(GPIO_TypeDef *port, uint16_t pin);
void mock_tim_set_compare(TIM_HandleTypeDef *htim, uint32_t channel, uint32_t compare);

#define __HAL_TIM_SET_COMPARE(htim, ch, val) mock_tim_set_compare((htim), (ch), (uint32_t)(val))

#endif /* __STM32F1XX_HAL_H */
