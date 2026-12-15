#ifndef MOCK_STM32F1XX_H
#define MOCK_STM32F1XX_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/*
 * Minimal host-test STM32F103 register map & CMSIS bit definitions so the real
 * Dock V2 C driver sources compile unchanged under host C11 (-Wall -Wextra -Werror)
 * and execute deterministic fault-injection & protocol-order tests.
 */

typedef struct {
    volatile uint32_t CR;
    volatile uint32_t CFGR;
    volatile uint32_t AHBENR;
    volatile uint32_t APB2ENR;
    volatile uint32_t APB1ENR;
} Mock_RCC_TypeDef;

typedef struct {
    volatile uint32_t ACR;
} Mock_FLASH_TypeDef;

typedef struct {
    volatile uint32_t MAPR;
} Mock_AFIO_TypeDef;

typedef struct {
    volatile uint32_t CRL;
    volatile uint32_t CRH;
    volatile uint32_t IDR;
    volatile uint32_t ODR;
    volatile uint32_t BSRR;
} Mock_GPIO_TypeDef;

typedef struct {
    volatile uint32_t SR;
    volatile uint32_t DR;
    volatile uint32_t BRR;
    volatile uint32_t CR1;
} Mock_USART_TypeDef;

typedef struct {
    volatile uint32_t CR1;
    volatile uint32_t CR2;
    volatile uint32_t SR;
    volatile uint32_t DR;
} Mock_SPI_TypeDef;

typedef struct {
    volatile uint32_t CR1;
    volatile uint32_t CR2;
    volatile uint32_t OAR1;
    volatile uint32_t OAR2;
    volatile uint32_t DR;
    volatile uint32_t SR1;
    volatile uint32_t SR2;
    volatile uint32_t CCR;
    volatile uint32_t TRISE;
} Mock_I2C_TypeDef;

typedef struct {
    volatile uint32_t CR1;
    volatile uint32_t EGR;
    volatile uint32_t CCMR2;
    volatile uint32_t CCER;
    volatile uint32_t PSC;
    volatile uint32_t ARR;
    volatile uint32_t CCR3;
} Mock_TIM_TypeDef;

typedef struct {
    volatile uint32_t SR;
    volatile uint32_t CR1;
    volatile uint32_t CR2;
    volatile uint32_t SMPR2;
    volatile uint32_t SQR1;
    volatile uint32_t SQR3;
    volatile uint32_t DR;
} Mock_ADC_TypeDef;

typedef struct {
    volatile uint32_t ISR;
    volatile uint32_t IFCR;
} Mock_DMA_TypeDef;

typedef struct {
    volatile uint32_t CCR;
    volatile uint32_t CNDTR;
    volatile uintptr_t CPAR;
    volatile uintptr_t CMAR;
} Mock_DMA_Channel_TypeDef;

typedef struct {
    volatile uint32_t TIR;
    volatile uint32_t TDTR;
    volatile uint32_t TDLR;
    volatile uint32_t TDHR;
} Mock_CAN_TxMailBox_TypeDef;

typedef struct {
    volatile uint32_t RIR;
    volatile uint32_t RDTR;
    volatile uint32_t RDLR;
    volatile uint32_t RDHR;
} Mock_CAN_FIFOMailBox_TypeDef;

typedef struct {
    volatile uint32_t FR1;
    volatile uint32_t FR2;
} Mock_CAN_FilterRegister_TypeDef;

typedef struct {
    volatile uint32_t MCR;
    volatile uint32_t MSR;
    volatile uint32_t TSR;
    volatile uint32_t RF0R;
    volatile uint32_t BTR;
    Mock_CAN_TxMailBox_TypeDef sTxMailBox[3];
    Mock_CAN_FIFOMailBox_TypeDef sFIFOMailBox[2];
    volatile uint32_t FMR;
    volatile uint32_t FM1R;
    volatile uint32_t FS1R;
    volatile uint32_t FFA1R;
    volatile uint32_t FA1R;
    Mock_CAN_FilterRegister_TypeDef sFilterRegister[14];
} Mock_CAN_TypeDef;

extern Mock_RCC_TypeDef g_mock_rcc;
extern Mock_FLASH_TypeDef g_mock_flash;
extern Mock_AFIO_TypeDef g_mock_afio;
extern Mock_GPIO_TypeDef g_mock_gpioa;
extern Mock_GPIO_TypeDef g_mock_gpiob;
extern Mock_USART_TypeDef g_mock_usart1;
extern Mock_SPI_TypeDef g_mock_spi1;
extern Mock_I2C_TypeDef g_mock_i2c1;
extern Mock_TIM_TypeDef g_mock_tim3;
extern Mock_ADC_TypeDef g_mock_adc1;
extern Mock_DMA_TypeDef g_mock_dma1;
extern Mock_DMA_Channel_TypeDef g_mock_dma1_ch1;
extern Mock_CAN_TypeDef g_mock_can1;
extern uint32_t SystemCoreClock;

#define RCC           (&g_mock_rcc)
#define FLASH         (&g_mock_flash)
#define AFIO          (&g_mock_afio)
#define GPIOA         (&g_mock_gpioa)
#define GPIOB         (&g_mock_gpiob)
#define USART1        (&g_mock_usart1)
#define SPI1          (&g_mock_spi1)
#define I2C1          (&g_mock_i2c1)
#define TIM3          (&g_mock_tim3)
#define ADC1          (&g_mock_adc1)
#define DMA1          (&g_mock_dma1)
#define DMA1_Channel1 (&g_mock_dma1_ch1)
#define CAN1          (&g_mock_can1)

/* RCC CR & CFGR bits (matching ST stm32f103xb.h) */
#define RCC_CR_HSEON         (1UL << 16U)
#define RCC_CR_HSERDY        (1UL << 17U)
#define RCC_CR_PLLON         (1UL << 24U)
#define RCC_CR_PLLRDY        (1UL << 25U)

#define RCC_CFGR_SW          (3UL << 0U)
#define RCC_CFGR_SW_PLL      (2UL << 0U)
#define RCC_CFGR_SWS         (3UL << 2U)
#define RCC_CFGR_SWS_HSI     (0UL << 2U)
#define RCC_CFGR_SWS_HSE     (1UL << 2U)
#define RCC_CFGR_SWS_PLL     (2UL << 2U)
#define RCC_CFGR_HPRE_Pos    4U
#define RCC_CFGR_HPRE        (0xFUL << RCC_CFGR_HPRE_Pos)
#define RCC_CFGR_HPRE_DIV1   (0x0UL << RCC_CFGR_HPRE_Pos)
#define RCC_CFGR_PPRE1_Pos   8U
#define RCC_CFGR_PPRE1       (0x7UL << RCC_CFGR_PPRE1_Pos)
#define RCC_CFGR_PPRE1_DIV2  (0x4UL << RCC_CFGR_PPRE1_Pos)
#define RCC_CFGR_PPRE2_Pos   11U
#define RCC_CFGR_PPRE2       (0x7UL << RCC_CFGR_PPRE2_Pos)
#define RCC_CFGR_PPRE2_DIV1  (0x0UL << RCC_CFGR_PPRE2_Pos)
#define RCC_CFGR_ADCPRE      (0x3UL << 14U)
#define RCC_CFGR_ADCPRE_DIV6 (0x2UL << 14U)
#define RCC_CFGR_PLLSRC      (1UL << 16U)
#define RCC_CFGR_PLLXTPRE    (1UL << 17U)
#define RCC_CFGR_PLLMULL_Pos 18U
#define RCC_CFGR_PLLMULL     (0xFUL << RCC_CFGR_PLLMULL_Pos)
#define RCC_CFGR_PLLMULL9    (0x7UL << RCC_CFGR_PLLMULL_Pos)

/* FLASH & AFIO bits */
#define FLASH_ACR_LATENCY       (7UL << 0U)
#define FLASH_ACR_LATENCY_2     (2UL << 0U)
#define FLASH_ACR_PRFTBE        (1UL << 4U)
#define AFIO_MAPR_SPI1_REMAP    (1UL << 0U)
#define AFIO_MAPR_I2C1_REMAP    (1UL << 1U)
#define AFIO_MAPR_USART1_REMAP  (1UL << 2U)
#define AFIO_MAPR_TIM3_REMAP    (3UL << 10U)
#define AFIO_MAPR_CAN_REMAP     (3UL << 13U)
#define AFIO_MAPR_CAN_REMAP_REMAP2 (2UL << 13U)
#define AFIO_MAPR_SWJ_CFG       (7UL << 24U)
#define AFIO_MAPR_SWJ_CFG_JTAGDISABLE (2UL << 24U)

/* RCC bits */
#define RCC_AHBENR_DMA1EN    (1UL << 0U)
#define RCC_APB2ENR_AFIOEN   (1UL << 0U)
#define RCC_APB2ENR_IOPAEN   (1UL << 2U)
#define RCC_APB2ENR_IOPBEN   (1UL << 3U)
#define RCC_APB2ENR_IOPCEN   (1UL << 4U)
#define RCC_APB2ENR_ADC1EN   (1UL << 9U)
#define RCC_APB2ENR_SPI1EN   (1UL << 12U)
#define RCC_APB2ENR_USART1EN (1UL << 14U)
#define RCC_APB1ENR_TIM3EN   (1UL << 1U)
#define RCC_APB1ENR_I2C1EN   (1UL << 21U)
#define RCC_APB1ENR_CAN1EN   (1UL << 25U)

/* GPIO bits */
#define GPIO_CRL_MODE0   (3UL << 0U)
#define GPIO_CRL_CNF0    (3UL << 2U)
#define GPIO_CRL_CNF0_1  (2UL << 2U)
#define GPIO_CRL_MODE1   (3UL << 4U)
#define GPIO_CRL_CNF1    (3UL << 6U)
#define GPIO_CRL_MODE4   (3UL << 16U)
#define GPIO_CRL_CNF4    (3UL << 18U)
#define GPIO_CRL_MODE5   (3UL << 20U)
#define GPIO_CRL_CNF5    (3UL << 22U)
#define GPIO_CRL_CNF5_1  (2UL << 22U)
#define GPIO_CRL_MODE6   (3UL << 24U)
#define GPIO_CRL_MODE6_1 (2UL << 24U)
#define GPIO_CRL_CNF6    (3UL << 26U)
#define GPIO_CRL_CNF6_0  (1UL << 26U)
#define GPIO_CRL_MODE7   (3UL << 28U)
#define GPIO_CRL_MODE7_1 (2UL << 28U)
#define GPIO_CRL_CNF7    (3UL << 30U)
#define GPIO_CRL_CNF7_0  (1UL << 30U)
#define GPIO_CRL_CNF7_1  (2UL << 30U)

#define GPIO_CRH_MODE8   (3UL << 0U)
#define GPIO_CRH_CNF8    (3UL << 2U)
#define GPIO_CRH_CNF8_1  (2UL << 2U)
#define GPIO_CRH_MODE9   (3UL << 4U)
#define GPIO_CRH_CNF9    (3UL << 6U)
#define GPIO_CRH_CNF9_1  (2UL << 6U)
#define GPIO_CRH_MODE10  (3UL << 8U)
#define GPIO_CRH_CNF10   (3UL << 10U)
#define GPIO_CRH_CNF10_0 (1UL << 10U)
#define GPIO_CRH_MODE12   (3UL << 16U)
#define GPIO_CRH_MODE12_1 (2UL << 16U)
#define GPIO_CRH_CNF12    (3UL << 18U)
#define GPIO_CRH_CNF12_0  (1UL << 18U)

#define GPIO_IDR_IDR7    (1UL << 7U)
#define GPIO_BSRR_BS4    (1UL << 4U)
#define GPIO_BSRR_BR4    (1UL << 20U)
#define GPIO_BSRR_BS6    (1UL << 6U)
#define GPIO_BSRR_BR6    (1UL << 22U)
#define GPIO_BSRR_BS7    (1UL << 7U)
#define GPIO_BSRR_BR7    (1UL << 23U)
#define GPIO_BSRR_BS8    (1UL << 8U)
#define GPIO_BSRR_BS12   (1UL << 12U)
#define GPIO_BSRR_BR12   (1UL << 28U)

/* USART bits */
#define USART_SR_TXE  (1UL << 7U)
#define USART_CR1_RE  (1UL << 2U)
#define USART_CR1_TE  (1UL << 3U)
#define USART_CR1_UE  (1UL << 13U)

/* SPI bits */
#define SPI_CR1_MSTR  (1UL << 2U)
#define SPI_CR1_BR_0  (1UL << 3U)
#define SPI_CR1_BR_1  (1UL << 4U)
#define SPI_CR1_SPE   (1UL << 6U)
#define SPI_CR1_SSI   (1UL << 8U)
#define SPI_CR1_SSM   (1UL << 9U)
#define SPI_SR_RXNE   (1UL << 0U)
#define SPI_SR_TXE    (1UL << 1U)

/* I2C bits */
#define I2C_CR1_PE    (1UL << 0U)
#define I2C_CR1_START (1UL << 8U)
#define I2C_CR1_STOP  (1UL << 9U)
#define I2C_CR1_ACK   (1UL << 10U)
#define I2C_CR1_POS   (1UL << 11U)
#define I2C_CR1_SWRST (1UL << 15U)
#define I2C_CR2_FREQ  0x3FUL
#define I2C_CCR_CCR   0xFFFUL
#define I2C_TRISE_TRISE 0x3FUL
#define I2C_SR1_SB    (1UL << 0U)
#define I2C_SR1_ADDR  (1UL << 1U)
#define I2C_SR1_BTF   (1UL << 2U)
#define I2C_SR1_RXNE  (1UL << 6U)
#define I2C_SR1_TXE   (1UL << 7U)
#define I2C_SR1_AF    (1UL << 10U)
#define I2C_SR2_BUSY  (1UL << 1U)

/* TIM3 bits */
#define TIM_CR1_CEN       (1UL << 0U)
#define TIM_CR1_ARPE      (1UL << 7U)
#define TIM_EGR_UG        (1UL << 0U)
#define TIM_CCMR2_OC3PE   (1UL << 3U)
#define TIM_CCMR2_OC3M    (7UL << 4U)
#define TIM_CCMR2_OC3M_1  (2UL << 4U)
#define TIM_CCMR2_OC3M_2  (4UL << 4U)
#define TIM_CCER_CC3E     (1UL << 8U)

/* ADC1 bits */
#define ADC_CR1_SCAN       (1UL << 8U)
#define ADC_CR2_ADON       (1UL << 0U)
#define ADC_CR2_CONT       (1UL << 1U)
#define ADC_CR2_CAL        (1UL << 2U)
#define ADC_CR2_RSTCAL     (1UL << 3U)
#define ADC_CR2_DMA        (1UL << 8U)
#define ADC_CR2_EXTSEL     (7UL << 17U)
#define ADC_CR2_EXTTRIG    (1UL << 20U)
#define ADC_CR2_SWSTART    (1UL << 22U)
#define ADC_SMPR2_SMP0_Pos 0U
#define ADC_SMPR2_SMP1_Pos 3U
#define ADC_SQR1_L_Pos     20U
#define ADC_SQR3_SQ1_Pos   0U
#define ADC_SQR3_SQ2_Pos   5U

/* DMA1 bits */
#define DMA_ISR_TCIF1   (1UL << 1U)
#define DMA_IFCR_CGIF1  (1UL << 0U)
#define DMA_CCR_EN      (1UL << 0U)
#define DMA_CCR_MINC    (1UL << 7U)
#define DMA_CCR_PSIZE_0 (1UL << 8U)
#define DMA_CCR_MSIZE_0 (1UL << 10U)

/* CAN1 bits */
#define CAN_MCR_INRQ     (1UL << 0U)
#define CAN_MCR_SLEEP    (1UL << 1U)
#define CAN_MSR_INAK     (1UL << 0U)
#define CAN_TSR_TME0     (1UL << 26U)
#define CAN_RF0R_FMP0    (3UL << 0U)
#define CAN_RF0R_RFOM0   (1UL << 5U)
#define CAN_BTR_BRP      0x3FFUL
#define CAN_BTR_TS1_Pos  16U
#define CAN_BTR_TS1      (0xFUL << CAN_BTR_TS1_Pos)
#define CAN_BTR_TS2_Pos  20U
#define CAN_BTR_TS2      (0x7UL << CAN_BTR_TS2_Pos)
#define CAN_BTR_SJW_Pos  24U
#define CAN_BTR_LBKM     (1UL << 30U)
#define CAN_BTR_SILM     (1UL << 31U)
#define CAN_FMR_FINIT    (1UL << 0U)
#define CAN_FA1R_FACT0   (1UL << 0U)
#define CAN_FS1R_FSC0    (1UL << 0U)
#define CAN_FM1R_FBM0    (1UL << 0U)
#define CAN_FFA1R_FFA0   (1UL << 0U)
#define CAN_TI0R_TXRQ    (1UL << 0U)
#define CAN_TI0R_STID_Pos 21U
#define CAN_RI0R_STID_Pos 21U

/* Host mock hooks called by driver & BSP sources under SCHFIRM_HOST_TEST */
void mock_rcc_on_cr_write(void);
void mock_rcc_on_cfgr_write(void);
uint32_t SysTick_Config(uint32_t ticks);
void mock_on_irq_change(bool disabled);
void mock_uart1_on_tx(uint8_t byte);
void mock_spi1_cs(bool high);
void mock_spi1_on_tx(uint8_t tx);
void mock_i2c_on_recovery_clock(uint8_t clock_num);
void mock_i2c_on_wait_flag(uint32_t flag);
void mock_i2c_on_cr1_action(uint32_t action);
void mock_i2c_on_dr_write(uint8_t val);
uint8_t mock_i2c_on_dr_read(void);
void mock_adc_on_cal_poll(uint32_t flag);
void mock_adc_dma_on_start(volatile uint16_t *buf, uint32_t num_samples, uint16_t tim3_ccr3);
void mock_can1_on_mcr_write(void);
void mock_can1_on_txrq(void);

static inline void __disable_irq(void)
{
    mock_on_irq_change(true);
}

static inline void __enable_irq(void)
{
    mock_on_irq_change(false);
}

static inline void __NOP(void)
{
}

#endif /* MOCK_STM32F1XX_H */
