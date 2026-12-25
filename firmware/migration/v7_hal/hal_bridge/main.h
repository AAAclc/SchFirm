#ifndef __MAIN_H
#define __MAIN_H

#include "stm32f1xx_hal.h"

/* V7 Balance Car carrier pin assignments (verified against V7-sch.json U1 and source Core/Inc/main.h). */
#define LED_Pin             GPIO_PIN_13
#define LED_GPIO_Port       GPIOC
#define key1_down_Pin       GPIO_PIN_14
#define key1_down_GPIO_Port GPIOC
#define key1_left_Pin       GPIO_PIN_15
#define key1_left_GPIO_Port GPIOC
#define key1_up_Pin         GPIO_PIN_2
#define key1_up_GPIO_Port   GPIOA
#define key1_right_Pin      GPIO_PIN_3
#define key1_right_GPIO_Port GPIOA
#define M1BRK_Pin           GPIO_PIN_4
#define M1BRK_GPIO_Port     GPIOA
#define M2BRK_Pin           GPIO_PIN_5
#define M2BRK_GPIO_Port     GPIOA
#define M1Dir_Pin           GPIO_PIN_0
#define M1Dir_GPIO_Port     GPIOB
#define M2Dir_Pin           GPIO_PIN_1
#define M2Dir_GPIO_Port     GPIOB

#endif /* __MAIN_H */
