#ifndef DRV_I2C_SHT30_H
#define DRV_I2C_SHT30_H

#include <stdbool.h>
#include <stdint.h>

#define SHT30_I2C_ADDR_7BIT            0x44U
#define I2C_MAX_RECOVERY_CLOCKS        9U
#define I2C_RECOVERY_CONSECUTIVE_GOAL  3U

/* SHT30 datasheet operating range: -40.00 C .. +125.00 C, 0.00 .. 100.00 %RH */
#define SHT30_VALID_TEMP_MIN_C100      (-4000)
#define SHT30_VALID_TEMP_MAX_C100      12500
#define SHT30_VALID_RH_MAX_C100        10000U

typedef enum {
    I2C_OK = 0,
    I2C_ERR_TIMEOUT = 1,
    I2C_ERR_NACK = 2,
    I2C_ERR_BUS_STUCK = 3,
    I2C_ERR_CRC = 4,
    I2C_ERR_RANGE = 5,
    I2C_ERR_INVALID_ARG = 6
} i2c_status_t;

typedef struct {
    int32_t temp_centi_c;  /* Temperature in 0.01 degC */
    uint32_t rh_centi_pct; /* Relative humidity in 0.01 %RH */
    uint16_t raw_temp;
    uint16_t raw_rh;
} sht30_reading_t;

typedef struct {
    uint8_t clocks_sent;
    bool sda_released;
    bool stop_sent;
    bool bus_idle_after_reinit;
} i2c_recovery_info_t;

typedef struct {
    i2c_recovery_info_t bus_recovery;
    uint8_t valid_consecutive_frames;
    uint8_t required_frames;
    i2c_status_t last_frame_status;
    sht30_reading_t last_reading;
} i2c_recovery_verify_t;

void drv_i2c1_init(uint32_t apb1_hz);
uint8_t drv_sht30_crc8(const uint8_t *data, uint8_t len);
bool drv_sht30_validate_reading(const sht30_reading_t *reading);
i2c_status_t drv_i2c1_recover_bus(uint32_t apb1_hz, i2c_recovery_info_t *out_info);
i2c_status_t drv_sht30_read_single(uint32_t apb1_hz, sht30_reading_t *out_reading, uint32_t timeout_ms);
i2c_status_t drv_i2c1_verify_recovery(
    uint32_t apb1_hz,
    uint8_t required_frames,
    uint32_t frame_timeout_ms,
    uint32_t total_timeout_ms,
    i2c_recovery_verify_t *out_verify
);

#endif /* DRV_I2C_SHT30_H */
