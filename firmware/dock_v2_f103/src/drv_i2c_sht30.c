#include <stddef.h>
#include "drv_i2c_sht30.h"
#include "bsp_dock_v2.h"
#ifdef SCHFIRM_HOST_TEST
#include "mock_stm32f1xx.h"
#define I2C_BTF_CRIT_LOOP_GUARD 64UL
#else
#include "stm32f1xx.h"
#define I2C_BTF_CRIT_LOOP_GUARD 200000UL
#endif

static void i2c1_configure_af_pins(void)
{
    /* PB6 (SCL), PB7 (SDA): Alternate-function open-drain 50 MHz */
    GPIOB->CRL &= ~(GPIO_CRL_MODE6 | GPIO_CRL_CNF6 | GPIO_CRL_MODE7 | GPIO_CRL_CNF7);
    GPIOB->CRL |= GPIO_CRL_MODE6 | GPIO_CRL_CNF6 | GPIO_CRL_MODE7 | GPIO_CRL_CNF7;
}

static void i2c1_configure_gpio_od_pins(void)
{
    /* PB6 (SCL), PB7 (SDA): General-purpose open-drain 2 MHz for bus recovery */
    GPIOB->BSRR = GPIO_BSRR_BS6 | GPIO_BSRR_BS7;
    GPIOB->CRL &= ~(GPIO_CRL_MODE6 | GPIO_CRL_CNF6 | GPIO_CRL_MODE7 | GPIO_CRL_CNF7);
    GPIOB->CRL |= GPIO_CRL_MODE6_1 | GPIO_CRL_CNF6_0 | GPIO_CRL_MODE7_1 | GPIO_CRL_CNF7_0;
}

void drv_i2c1_init(uint32_t apb1_hz)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPBEN;
    RCC->APB1ENR |= RCC_APB1ENR_I2C1EN;

    i2c1_configure_af_pins();

    I2C1->CR1 = I2C_CR1_SWRST;
    I2C1->CR1 = 0U;

    uint32_t pclk_mhz = apb1_hz / 1000000UL;
    if (pclk_mhz < 2UL) {
        pclk_mhz = 2UL;
    }
    I2C1->CR2 = pclk_mhz & I2C_CR2_FREQ;
    /* Standard mode 100 kHz: CCR = Fpclk1 / (2 * 100 kHz), TRISE = pclk_mhz + 1 */
    I2C1->CCR = (apb1_hz / 200000UL) & I2C_CCR_CCR;
    I2C1->TRISE = (pclk_mhz + 1UL) & I2C_TRISE_TRISE;
    I2C1->CR1 = I2C_CR1_PE;
}

uint8_t drv_sht30_crc8(const uint8_t *data, uint8_t len)
{
    uint8_t crc = 0xFFU;
    for (uint8_t i = 0U; i < len; i++) {
        crc ^= data[i];
        for (uint8_t bit = 0U; bit < 8U; bit++) {
            if ((crc & 0x80U) != 0U) {
                crc = (uint8_t)((crc << 1U) ^ 0x31U);
            } else {
                crc = (uint8_t)(crc << 1U);
            }
        }
    }
    return crc;
}

bool drv_sht30_validate_reading(const sht30_reading_t *reading)
{
    if (reading == NULL) {
        return false;
    }
    return (reading->temp_centi_c >= SHT30_VALID_TEMP_MIN_C100) &&
           (reading->temp_centi_c <= SHT30_VALID_TEMP_MAX_C100) &&
           (reading->rh_centi_pct <= SHT30_VALID_RH_MAX_C100);
}

i2c_status_t drv_i2c1_recover_bus(uint32_t apb1_hz, i2c_recovery_info_t *out_info)
{
    i2c_recovery_info_t info = {0U, false, false, false};

    I2C1->CR1 = 0U;
    i2c1_configure_gpio_od_pins();
    bsp_delay_us(10U);

    for (uint8_t pulse = 0U; pulse < I2C_MAX_RECOVERY_CLOCKS; pulse++) {
        if ((GPIOB->IDR & GPIO_IDR_IDR7) != 0U) {
            info.sda_released = true;
            break;
        }
        GPIOB->BSRR = GPIO_BSRR_BR6; /* SCL low */
        bsp_delay_us(10U);
        GPIOB->BSRR = GPIO_BSRR_BS6; /* SCL high */
        bsp_delay_us(10U);
        info.clocks_sent++;
#ifdef SCHFIRM_HOST_TEST
        mock_i2c_on_recovery_clock(info.clocks_sent);
#endif
    }

    if ((GPIOB->IDR & GPIO_IDR_IDR7) != 0U) {
        info.sda_released = true;
        /* Generate STOP condition: SDA low -> SCL high -> SDA high */
        GPIOB->BSRR = GPIO_BSRR_BR7;
        bsp_delay_us(10U);
        GPIOB->BSRR = GPIO_BSRR_BS6;
        bsp_delay_us(10U);
        GPIOB->BSRR = GPIO_BSRR_BS7;
        bsp_delay_us(10U);
        info.stop_sent = true;
    }

    drv_i2c1_init(apb1_hz);
    info.bus_idle_after_reinit = ((I2C1->SR2 & I2C_SR2_BUSY) == 0U);
    if (out_info != NULL) {
        *out_info = info;
    }
    return (info.sda_released && info.bus_idle_after_reinit) ? I2C_OK : I2C_ERR_BUS_STUCK;
}

static i2c_status_t wait_sr1_flag(uint32_t flag, uint32_t start_ms, uint32_t timeout_ms)
{
    while ((I2C1->SR1 & flag) == 0U) {
        if ((I2C1->SR1 & I2C_SR1_AF) != 0U) {
            I2C1->SR1 &= ~I2C_SR1_AF;
            I2C1->CR1 &= ~I2C_CR1_POS;
            I2C1->CR1 |= I2C_CR1_STOP;
            return I2C_ERR_NACK;
        }
        if ((bsp_millis() - start_ms) >= timeout_ms) {
            I2C1->CR1 &= ~I2C_CR1_POS;
            I2C1->CR1 |= I2C_CR1_STOP;
            return I2C_ERR_TIMEOUT;
        }
#ifdef SCHFIRM_HOST_TEST
        mock_i2c_on_wait_flag(flag);
#endif
    }
    return I2C_OK;
}

static i2c_status_t i2c1_write_bytes(uint8_t addr7, const uint8_t *buf, uint8_t len, uint32_t timeout_ms)
{
    uint32_t start = bsp_millis();
    if ((I2C1->SR2 & I2C_SR2_BUSY) != 0U) {
        return I2C_ERR_BUS_STUCK;
    }

    I2C1->CR1 &= ~I2C_CR1_POS;
    I2C1->CR1 |= I2C_CR1_START;
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_cr1_action(I2C_CR1_START);
#endif
    i2c_status_t st = wait_sr1_flag(I2C_SR1_SB, start, timeout_ms);
    if (st != I2C_OK) {
        return st;
    }

    I2C1->DR = (uint8_t)(addr7 << 1U);
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_dr_write((uint8_t)(addr7 << 1U));
#endif
    st = wait_sr1_flag(I2C_SR1_ADDR, start, timeout_ms);
    if (st != I2C_OK) {
        return st;
    }
    (void)I2C1->SR1;
    (void)I2C1->SR2;

    for (uint8_t i = 0U; i < len; i++) {
        st = wait_sr1_flag(I2C_SR1_TXE, start, timeout_ms);
        if (st != I2C_OK) {
            return st;
        }
        I2C1->DR = buf[i];
#ifdef SCHFIRM_HOST_TEST
        mock_i2c_on_dr_write(buf[i]);
#endif
    }

    st = wait_sr1_flag(I2C_SR1_BTF, start, timeout_ms);
    I2C1->CR1 |= I2C_CR1_STOP;
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_cr1_action(I2C_CR1_STOP);
#endif
    return st;
}

static uint8_t i2c1_read_dr(void)
{
#ifdef SCHFIRM_HOST_TEST
    return mock_i2c_on_dr_read();
#else
    return (uint8_t)I2C1->DR;
#endif
}

/*
 * P0-4c: STM32F103 RM0008 §26.3.3 Method 2 & STM32Cube_FW_F1_V1.8.7 HAL_I2C_Master_Receive
 * aligned master receive sequence (handles 1, 2, and >=3 bytes with exact last-3-bytes BTF/ACK/STOP ordering).
 */
static i2c_status_t i2c1_read_bytes(uint8_t addr7, uint8_t *buf, uint8_t len, uint32_t timeout_ms)
{
    uint32_t start = bsp_millis();
    if ((buf == NULL) || (len == 0U)) {
        return I2C_ERR_INVALID_ARG;
    }
    if ((I2C1->SR2 & I2C_SR2_BUSY) != 0U) {
        return I2C_ERR_BUS_STUCK;
    }

    I2C1->CR1 &= ~I2C_CR1_POS;
    I2C1->CR1 |= I2C_CR1_ACK | I2C_CR1_START;
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_cr1_action(I2C_CR1_START);
#endif
    i2c_status_t st = wait_sr1_flag(I2C_SR1_SB, start, timeout_ms);
    if (st != I2C_OK) {
        return st;
    }

    I2C1->DR = (uint8_t)((addr7 << 1U) | 0x01U);
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_dr_write((uint8_t)((addr7 << 1U) | 0x01U));
#endif
    st = wait_sr1_flag(I2C_SR1_ADDR, start, timeout_ms);
    if (st != I2C_OK) {
        return st;
    }

    if (len == 1U) {
        I2C1->CR1 &= ~I2C_CR1_ACK;
        __disable_irq();
        (void)I2C1->SR1;
        (void)I2C1->SR2;
        I2C1->CR1 |= I2C_CR1_STOP;
#ifdef SCHFIRM_HOST_TEST
        mock_i2c_on_cr1_action(I2C_CR1_STOP);
#endif
        __enable_irq();

        st = wait_sr1_flag(I2C_SR1_RXNE, start, timeout_ms);
        if (st != I2C_OK) {
            return st;
        }
        buf[0] = i2c1_read_dr();
        return I2C_OK;
    }

    if (len == 2U) {
        I2C1->CR1 |= I2C_CR1_POS;
        __disable_irq();
        (void)I2C1->SR1;
        (void)I2C1->SR2;
        I2C1->CR1 &= ~I2C_CR1_ACK;
        __enable_irq();

        st = wait_sr1_flag(I2C_SR1_BTF, start, timeout_ms);
        if (st != I2C_OK) {
            I2C1->CR1 &= ~I2C_CR1_POS;
            return st;
        }
        __disable_irq();
        I2C1->CR1 |= I2C_CR1_STOP;
#ifdef SCHFIRM_HOST_TEST
        mock_i2c_on_cr1_action(I2C_CR1_STOP);
#endif
        buf[0] = i2c1_read_dr();
        __enable_irq();
        buf[1] = i2c1_read_dr();
        I2C1->CR1 &= ~I2C_CR1_POS;
        return I2C_OK;
    }

    /* len >= 3 (e.g., SHT30 6-byte frame): clear ADDR with ACK enabled */
    (void)I2C1->SR1;
    (void)I2C1->SR2;

    uint8_t idx = 0U;
    uint8_t remaining = len;
    while (remaining > 3U) {
        st = wait_sr1_flag(I2C_SR1_RXNE, start, timeout_ms);
        if (st != I2C_OK) {
            return st;
        }
        buf[idx++] = i2c1_read_dr();
        remaining--;
    }

    /* Last 3 bytes (N-2, N-1, N): wait BTF -> clear ACK -> [irq off: read N-2 -> wait BTF -> set STOP -> read N-1] -> read N */
    st = wait_sr1_flag(I2C_SR1_BTF, start, timeout_ms);
    if (st != I2C_OK) {
        return st;
    }
    I2C1->CR1 &= ~I2C_CR1_ACK;
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_cr1_action(0U); /* record ACK cleared */
#endif

    __disable_irq();
    buf[idx++] = i2c1_read_dr(); /* Read N-2 */

    uint32_t btf_guard = I2C_BTF_CRIT_LOOP_GUARD;
    while ((I2C1->SR1 & I2C_SR1_BTF) == 0U) {
#ifdef SCHFIRM_HOST_TEST
        mock_i2c_on_wait_flag(I2C_SR1_BTF);
#endif
        if (btf_guard == 0U) {
            I2C1->CR1 |= I2C_CR1_STOP;
#ifdef SCHFIRM_HOST_TEST
            mock_i2c_on_cr1_action(I2C_CR1_STOP);
#endif
            __enable_irq();
            return I2C_ERR_TIMEOUT;
        }
        btf_guard--;
    }

    I2C1->CR1 |= I2C_CR1_STOP;
#ifdef SCHFIRM_HOST_TEST
    mock_i2c_on_cr1_action(I2C_CR1_STOP);
#endif
    buf[idx++] = i2c1_read_dr(); /* Read N-1 */
    __enable_irq();

    buf[idx] = i2c1_read_dr();   /* Read N */
    return I2C_OK;
}

#define SHT30_MEAS_DELAY_MS 20U

static uint32_t remaining_budget_ms(uint32_t start_ms, uint32_t budget_ms)
{
    uint32_t elapsed = bsp_millis() - start_ms;
    if (elapsed >= budget_ms) {
        return 0U;
    }
    return budget_ms - elapsed;
}

i2c_status_t drv_sht30_read_single(uint32_t apb1_hz, sht30_reading_t *out_reading, uint32_t timeout_ms)
{
    /* SHT30 Single-Shot High Repeatability, Clock Stretching Disabled: 0x24 0x00 */
    static const uint8_t cmd[2] = {0x24U, 0x00U};
    uint8_t raw[6] = {0U};

    if (out_reading == NULL) {
        return I2C_ERR_INVALID_ARG;
    }
    if (timeout_ms == 0U) {
        return I2C_ERR_TIMEOUT;
    }

    uint32_t op_start = bsp_millis();
    uint32_t rem = remaining_budget_ms(op_start, timeout_ms);
    if (rem == 0U) {
        return I2C_ERR_TIMEOUT;
    }

    i2c_status_t st = i2c1_write_bytes(SHT30_I2C_ADDR_7BIT, cmd, 2U, rem);
    if (st == I2C_ERR_BUS_STUCK) {
        st = drv_i2c1_recover_bus(apb1_hz, NULL);
        if (st != I2C_OK) {
            return st;
        }
        rem = remaining_budget_ms(op_start, timeout_ms);
        if (rem == 0U) {
            return I2C_ERR_TIMEOUT;
        }
        st = i2c1_write_bytes(SHT30_I2C_ADDR_7BIT, cmd, 2U, rem);
    }
    if (st != I2C_OK) {
        return st;
    }

    /* SHT30 max high-repeatability measurement duration = 15.5 ms (wait 20 ms within remaining budget) */
    rem = remaining_budget_ms(op_start, timeout_ms);
    if (rem <= SHT30_MEAS_DELAY_MS) {
        return I2C_ERR_TIMEOUT;
    }
    bsp_delay_ms(SHT30_MEAS_DELAY_MS);

    rem = remaining_budget_ms(op_start, timeout_ms);
    if (rem == 0U) {
        return I2C_ERR_TIMEOUT;
    }

    st = i2c1_read_bytes(SHT30_I2C_ADDR_7BIT, raw, 6U, rem);
    if (st != I2C_OK) {
        return st;
    }

    if ((bsp_millis() - op_start) > timeout_ms) {
        return I2C_ERR_TIMEOUT;
    }

    if ((drv_sht30_crc8(&raw[0], 2U) != raw[2]) || (drv_sht30_crc8(&raw[3], 2U) != raw[5])) {
        return I2C_ERR_CRC;
    }

    uint16_t raw_t = (uint16_t)(((uint16_t)raw[0] << 8U) | raw[1]);
    uint16_t raw_rh = (uint16_t)(((uint16_t)raw[3] << 8U) | raw[4]);
    sht30_reading_t parsed = {
        .temp_centi_c = (int32_t)(((int64_t)17500 * raw_t) / 65535LL) - 4500,
        .rh_centi_pct = (uint32_t)(((uint64_t)10000U * raw_rh) / 65535ULL),
        .raw_temp = raw_t,
        .raw_rh = raw_rh
    };
    if (!drv_sht30_validate_reading(&parsed)) {
        return I2C_ERR_RANGE;
    }
    *out_reading = parsed;
    return I2C_OK;
}

i2c_status_t drv_i2c1_verify_recovery(
    uint32_t apb1_hz,
    uint8_t required_frames,
    uint32_t frame_timeout_ms,
    uint32_t total_timeout_ms,
    i2c_recovery_verify_t *out_verify
)
{
    i2c_recovery_verify_t v = {
        .bus_recovery = {0U, false, false, false},
        .valid_consecutive_frames = 0U,
        .required_frames = required_frames,
        .last_frame_status = I2C_ERR_BUS_STUCK,
        .last_reading = {0, 0U, 0U, 0U}
    };

    if (required_frames == 0U) {
        if (out_verify != NULL) {
            *out_verify = v;
        }
        return I2C_ERR_INVALID_ARG;
    }
    if (total_timeout_ms == 0U) {
        v.last_frame_status = I2C_ERR_TIMEOUT;
        if (out_verify != NULL) {
            *out_verify = v;
        }
        return I2C_ERR_TIMEOUT;
    }

    uint32_t start = bsp_millis();
    i2c_status_t rst = drv_i2c1_recover_bus(apb1_hz, &v.bus_recovery);
    if (rst != I2C_OK) {
        v.last_frame_status = rst;
        if (out_verify != NULL) {
            *out_verify = v;
        }
        return rst;
    }

    if (remaining_budget_ms(start, total_timeout_ms) == 0U) {
        v.last_frame_status = I2C_ERR_TIMEOUT;
        if (out_verify != NULL) {
            *out_verify = v;
        }
        return I2C_ERR_TIMEOUT;
    }

    /* P0-4b: Enforce unified total deadline across recovery, measurement wait, reads, and final check */
    for (uint8_t f = 0U; f < required_frames; f++) {
        uint32_t rem = remaining_budget_ms(start, total_timeout_ms);
        if (rem == 0U) {
            v.last_frame_status = I2C_ERR_TIMEOUT;
            if (out_verify != NULL) {
                *out_verify = v;
            }
            return I2C_ERR_TIMEOUT;
        }
        uint32_t eff_frame_budget = (frame_timeout_ms < rem) ? frame_timeout_ms : rem;
        sht30_reading_t sample = {0, 0U, 0U, 0U};
        i2c_status_t fst = drv_sht30_read_single(apb1_hz, &sample, eff_frame_budget);
        if ((fst == I2C_OK) && ((bsp_millis() - start) > total_timeout_ms)) {
            fst = I2C_ERR_TIMEOUT;
        }
        v.last_frame_status = fst;
        if (fst != I2C_OK) {
            if (out_verify != NULL) {
                *out_verify = v;
            }
            return fst;
        }
        v.last_reading = sample;
        v.valid_consecutive_frames++;
    }

    if ((bsp_millis() - start) > total_timeout_ms) {
        v.last_frame_status = I2C_ERR_TIMEOUT;
        if (out_verify != NULL) {
            *out_verify = v;
        }
        return I2C_ERR_TIMEOUT;
    }

    if (out_verify != NULL) {
        *out_verify = v;
    }
    return I2C_OK;
}
