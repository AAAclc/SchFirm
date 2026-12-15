#ifndef DRV_SPI_W25Q64_H
#define DRV_SPI_W25Q64_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define W25Q64_JEDEC_MFR_WINBOND 0xEFU
#define W25Q64_JEDEC_MEM_TYPE    0x40U
#define W25Q64_JEDEC_CAPACITY    0x17U

/* Dedicated last 4 KB test sector (only touched when explicitly authorized and confirmed) */
#define W25Q64_AUTHORIZED_TEST_SECTOR_ADDR 0x7FF000UL

typedef enum {
    FLASH_OK = 0,
    FLASH_ERR_TIMEOUT = 1,
    FLASH_ERR_ID_MISMATCH = 2,
    FLASH_ERR_VERIFY_CRC = 3,
    FLASH_ERR_NOT_AUTHORIZED = 4,
    FLASH_ERR_RANGE_UNCONFIRMED = 5
} flash_status_t;

typedef struct {
    uint8_t mfr_id;
    uint8_t mem_type;
    uint8_t capacity;
} w25q64_jedec_t;

typedef struct {
    bool allow_flash_write;
    bool jedec_verified;
    bool sector_range_confirmed;
    uint32_t sector_addr;
} w25q64_write_guard_t;

void drv_w25q64_init(void);
flash_status_t drv_w25q64_read_jedec(w25q64_jedec_t *out_id, uint32_t timeout_ms);
uint32_t drv_w25q64_crc32(const uint8_t *data, size_t len);
flash_status_t drv_w25q64_test_authorized_sector(
    const w25q64_write_guard_t *guard,
    uint32_t *out_crc_written,
    uint32_t *out_crc_read
);

#endif /* DRV_SPI_W25Q64_H */
