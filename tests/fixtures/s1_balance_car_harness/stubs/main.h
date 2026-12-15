#ifndef __MAIN_H
#define __MAIN_H

#include "stm32f1xx_hal.h"

extern GPIO_TypeDef g_mock_gpioa;
extern GPIO_TypeDef g_mock_gpiob;
extern GPIO_TypeDef g_mock_gpioc;

#define M1BRK_GPIO_Port (&g_mock_gpioa)
#define M1BRK_Pin       (1U << 4U)
#define M2BRK_GPIO_Port (&g_mock_gpioa)
#define M2BRK_Pin       (1U << 5U)

#define M1Dir_GPIO_Port (&g_mock_gpiob)
#define M1Dir_Pin       (1U << 0U)
#define M2Dir_GPIO_Port (&g_mock_gpiob)
#define M2Dir_Pin       (1U << 1U)

#define LED_GPIO_Port   (&g_mock_gpioc)
#define LED_Pin         (1U << 13U)

#endif /* __MAIN_H */
