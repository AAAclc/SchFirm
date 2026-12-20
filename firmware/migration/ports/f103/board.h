#pragma once
#include "stm32f10x.h"
#define TIMER_IRQ TIM2_IRQn
#define TIMER_HANDLER TIM2_IRQHandler
#define COUNT_DIV TIM2->PSC
#define PERIOD TIM2->ARR
#define RELOAD TIM2->EGR
#define TIMER_FLAGS TIM2->SR
#define IRQ_ENABLE TIM2->DIER
#define TIMER_RUN TIM2->CR1
#define SPI_CFG SPI1->CR1
#define SPI_FLAGS SPI1->SR
#define SPI_BYTE SPI1->DR
#define ADC_CFG ADC1->CR2
#define ADC_TIME ADC1->SMPR2
#define ADC_INPUT ADC1->SQR3
#define ADC_FLAGS ADC1->SR
#define ADC_VALUE ADC1->DR
