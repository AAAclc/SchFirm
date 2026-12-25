#ifndef __STM32F1XX_HAL_H
#define __STM32F1XX_HAL_H

#include <stdint.h>
#include "v7_board.h"

double fabs(double x);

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
    uint32_t port_id;
} GPIO_TypeDef;

typedef struct {
    uint32_t tim_id;
} TIM_HandleTypeDef;

typedef struct {
    uint32_t i2c_id;
} I2C_HandleTypeDef;

typedef struct {
    uint32_t uart_id;
} UART_HandleTypeDef;

#define GPIO_PIN_0  ((uint16_t)0x0001U)
#define GPIO_PIN_1  ((uint16_t)0x0002U)
#define GPIO_PIN_2  ((uint16_t)0x0004U)
#define GPIO_PIN_3  ((uint16_t)0x0008U)
#define GPIO_PIN_4  ((uint16_t)0x0010U)
#define GPIO_PIN_5  ((uint16_t)0x0020U)
#define GPIO_PIN_6  ((uint16_t)0x0040U)
#define GPIO_PIN_7  ((uint16_t)0x0080U)
#define GPIO_PIN_8  ((uint16_t)0x0100U)
#define GPIO_PIN_9  ((uint16_t)0x0200U)
#define GPIO_PIN_10 ((uint16_t)0x0400U)
#define GPIO_PIN_11 ((uint16_t)0x0800U)
#define GPIO_PIN_12 ((uint16_t)0x1000U)
#define GPIO_PIN_13 ((uint16_t)0x2000U)
#define GPIO_PIN_14 ((uint16_t)0x4000U)
#define GPIO_PIN_15 ((uint16_t)0x8000U)

#define TIM_CHANNEL_1   1U
#define TIM_CHANNEL_2   2U
#define TIM_CHANNEL_ALL 0xFFU

extern GPIO_TypeDef v7_gpioa_handle;
extern GPIO_TypeDef v7_gpiob_handle;
extern GPIO_TypeDef v7_gpioc_handle;

#define GPIOA (&v7_gpioa_handle)
#define GPIOB (&v7_gpiob_handle)
#define GPIOC (&v7_gpioc_handle)

HAL_StatusTypeDef HAL_TIM_Base_Start_IT(TIM_HandleTypeDef *htim);
HAL_StatusTypeDef HAL_TIM_PWM_Start(TIM_HandleTypeDef *htim, uint32_t channel);
HAL_StatusTypeDef HAL_TIM_Encoder_Start(TIM_HandleTypeDef *htim, uint32_t channel);
void HAL_GPIO_WritePin(GPIO_TypeDef *port, uint16_t pin, GPIO_PinState state);
GPIO_PinState HAL_GPIO_ReadPin(GPIO_TypeDef *port, uint16_t pin);
void HAL_GPIO_TogglePin(GPIO_TypeDef *port, uint16_t pin);

#define __HAL_TIM_SET_COMPARE(htim, ch, val) \
    v7_board_tim_set_compare((htim)->tim_id, (ch), (uint32_t)(val))
#define __HAL_TIM_GET_COUNTER(htim) \
    v7_board_tim_get_counter((htim)->tim_id)
#define __HAL_TIM_SET_COUNTER(htim, val) \
    v7_board_tim_set_counter((htim)->tim_id, (uint16_t)(val))

#endif /* __STM32F1XX_HAL_H */
