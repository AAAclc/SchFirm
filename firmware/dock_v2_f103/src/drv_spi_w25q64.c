#include "drv_spi_w25q64.h"
#include "bsp_dock_v2.h"
#ifdef SCHFIRM_HOST_TEST
#include "mock_stm32f1xx.h"
#else
#include "stm32f1xx.h"
#endif

#define W25Q_CMD_WRITE_ENABLE  0x06U
#define W25Q_CMD_READ_SR1      0x05U
#define W25Q_CMD_READ_DATA     0x03U
#define W25Q_CMD_PAGE_PROGRAM  0x02U
#define W25Q_CMD_SECTOR_ERASE  0x20U
#define W25Q_CMD_JEDEC_ID      0x9FU

static void cs_low(void)
{
    GPIOA->BSRR = GPIO_BSRR_BR4;
#ifdef SCHFIRM_HOST_TEST
    mock_spi1_cs(false);
#endif
}

static void cs_high(void)
{
    GPIOA->BSRR = GPIO_BSRR_BS4;
#ifdef SCHFIRM_HOST_TEST
    mock_spi1_cs(true);
#endif
}

void drv_w25q64_init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_SPI1EN;

    /* PA4: SW CS push-pull high; PA5(SCK)/PA7(MOSI): AF PP 50 MHz; PA6(MISO): input floating */
    cs_high();
    GPIOA->CRL &= ~(GPIO_CRL_MODE4 | GPIO_CRL_CNF4 | GPIO_CRL_MODE5 | GPIO_CRL_CNF5 |
                    GPIO_CRL_MODE6 | GPIO_CRL_CNF6 | GPIO_CRL_MODE7 | GPIO_CRL_CNF7);
    GPIOA->CRL |= GPIO_CRL_MODE4 |
                  GPIO_CRL_MODE5 | GPIO_CRL_CNF5_1 |
                  GPIO_CRL_CNF6_0 |
                  GPIO_CRL_MODE7 | GPIO_CRL_CNF7_1;

    /* SPI1 Mode 0, Master, SW NSS, fPCLK/16 (4.5 MHz @ 72 MHz) */
    SPI1->CR1 = 0U;
    SPI1->CR1 = SPI_CR1_MSTR | SPI_CR1_SSM | SPI_CR1_SSI | SPI_CR1_BR_1 | SPI_CR1_BR_0;
    SPI1->CR1 |= SPI_CR1_SPE;
}

static bool spi1_xfer_byte(uint8_t tx, uint8_t *rx_out, uint32_t timeout_ms)
{
    uint32_t start = bsp_millis();
    while ((SPI1->SR & SPI_SR_TXE) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return false;
        }
    }
    *((volatile uint8_t *)&SPI1->DR) = tx;
#ifdef SCHFIRM_HOST_TEST
    mock_spi1_on_tx(tx);
#endif

    while ((SPI1->SR & SPI_SR_RXNE) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return false;
        }
    }
    uint8_t val = *((volatile uint8_t *)&SPI1->DR);
    if (rx_out != NULL) {
        *rx_out = val;
    }
    return true;
}

flash_status_t drv_w25q64_read_jedec(w25q64_jedec_t *out_id, uint32_t timeout_ms)
{
    uint8_t buf[3] = {0U, 0U, 0U};
    if (out_id == NULL) {
        return FLASH_ERR_ID_MISMATCH;
    }
    out_id->mfr_id = 0U;
    out_id->mem_type = 0U;
    out_id->capacity = 0U;

    cs_low();
    bool ok = spi1_xfer_byte(W25Q_CMD_JEDEC_ID, NULL, timeout_ms) &&
              spi1_xfer_byte(0xFFU, &buf[0], timeout_ms) &&
              spi1_xfer_byte(0xFFU, &buf[1], timeout_ms) &&
              spi1_xfer_byte(0xFFU, &buf[2], timeout_ms);
    cs_high();

    if (!ok) {
        return FLASH_ERR_TIMEOUT;
    }
    out_id->mfr_id = buf[0];
    out_id->mem_type = buf[1];
    out_id->capacity = buf[2];

    if ((buf[0] != W25Q64_JEDEC_MFR_WINBOND) ||
        (buf[1] != W25Q64_JEDEC_MEM_TYPE) ||
        (buf[2] != W25Q64_JEDEC_CAPACITY)) {
        return FLASH_ERR_ID_MISMATCH;
    }
    return FLASH_OK;
}

uint32_t drv_w25q64_crc32(const uint8_t *data, size_t len)
{
    uint32_t crc = 0xFFFFFFFFUL;
    for (size_t i = 0U; i < len; i++) {
        crc ^= (uint32_t)data[i];
        for (uint8_t bit = 0U; bit < 8U; bit++) {
            if ((crc & 1UL) != 0UL) {
                crc = (crc >> 1U) ^ 0xEDB88320UL;
            } else {
                crc >>= 1U;
            }
        }
    }
    return ~crc;
}

static bool w25q_wait_ready(uint32_t timeout_ms)
{
    uint32_t start = bsp_millis();
    while ((bsp_millis() - start) < timeout_ms) {
        uint8_t sr1 = 0xFFU;
        cs_low();
        bool ok = spi1_xfer_byte(W25Q_CMD_READ_SR1, NULL, 10U) &&
                  spi1_xfer_byte(0xFFU, &sr1, 10U);
        cs_high();
        if (!ok) {
            return false;
        }
        if ((sr1 & 0x01U) == 0U) {
            return true;
        }
    }
    return false;
}

static bool w25q_write_enable(uint32_t timeout_ms)
{
    cs_low();
    bool ok = spi1_xfer_byte(W25Q_CMD_WRITE_ENABLE, NULL, timeout_ms);
    cs_high();
    return ok;
}

flash_status_t drv_w25q64_test_authorized_sector(
    const w25q64_write_guard_t *guard,
    uint32_t *out_crc_written,
    uint32_t *out_crc_read
)
{
    if (out_crc_written != NULL) {
        *out_crc_written = 0U;
    }
    if (out_crc_read != NULL) {
        *out_crc_read = 0U;
    }
    /* P0-4a hard safety gate: NO WREN/ERASE/PP may execute unless ALL preconditions pass */
    if ((guard == NULL) || (!guard->allow_flash_write)) {
        return FLASH_ERR_NOT_AUTHORIZED;
    }
    if (!guard->jedec_verified) {
        return FLASH_ERR_ID_MISMATCH;
    }
    if ((!guard->sector_range_confirmed) ||
        (guard->sector_addr != W25Q64_AUTHORIZED_TEST_SECTOR_ADDR)) {
        return FLASH_ERR_RANGE_UNCONFIRMED;
    }

    static const uint8_t pattern[16] = {
        0x53U, 0x43U, 0x48U, 0x46U, 0x49U, 0x52U, 0x4DU, 0x32U,
        0xA5U, 0x5AU, 0x12U, 0x34U, 0x56U, 0x78U, 0x9AU, 0xBCU
    };
    uint8_t readback[16] = {0U};
    const uint32_t addr = guard->sector_addr;

    if (!w25q_write_enable(20U)) {
        return FLASH_ERR_TIMEOUT;
    }
    cs_low();
    bool ok = spi1_xfer_byte(W25Q_CMD_SECTOR_ERASE, NULL, 20U) &&
              spi1_xfer_byte((uint8_t)(addr >> 16U), NULL, 20U) &&
              spi1_xfer_byte((uint8_t)(addr >> 8U), NULL, 20U) &&
              spi1_xfer_byte((uint8_t)(addr & 0xFFU), NULL, 20U);
    cs_high();
    if (!ok || !w25q_wait_ready(500U)) {
        return FLASH_ERR_TIMEOUT;
    }

    if (!w25q_write_enable(20U)) {
        return FLASH_ERR_TIMEOUT;
    }
    cs_low();
    ok = spi1_xfer_byte(W25Q_CMD_PAGE_PROGRAM, NULL, 20U) &&
         spi1_xfer_byte((uint8_t)(addr >> 16U), NULL, 20U) &&
         spi1_xfer_byte((uint8_t)(addr >> 8U), NULL, 20U) &&
         spi1_xfer_byte((uint8_t)(addr & 0xFFU), NULL, 20U);
    for (size_t i = 0U; ok && (i < sizeof(pattern)); i++) {
        ok = spi1_xfer_byte(pattern[i], NULL, 20U);
    }
    cs_high();
    if (!ok || !w25q_wait_ready(50U)) {
        return FLASH_ERR_TIMEOUT;
    }

    cs_low();
    ok = spi1_xfer_byte(W25Q_CMD_READ_DATA, NULL, 20U) &&
         spi1_xfer_byte((uint8_t)(addr >> 16U), NULL, 20U) &&
         spi1_xfer_byte((uint8_t)(addr >> 8U), NULL, 20U) &&
         spi1_xfer_byte((uint8_t)(addr & 0xFFU), NULL, 20U);
    for (size_t i = 0U; ok && (i < sizeof(readback)); i++) {
        ok = spi1_xfer_byte(0xFFU, &readback[i], 20U);
    }
    cs_high();
    if (!ok) {
        return FLASH_ERR_TIMEOUT;
    }

    uint32_t crc_w = drv_w25q64_crc32(pattern, sizeof(pattern));
    uint32_t crc_r = drv_w25q64_crc32(readback, sizeof(readback));
    if (out_crc_written != NULL) {
        *out_crc_written = crc_w;
    }
    if (out_crc_read != NULL) {
        *out_crc_read = crc_r;
    }
    return (crc_w == crc_r) ? FLASH_OK : FLASH_ERR_VERIFY_CRC;
}
