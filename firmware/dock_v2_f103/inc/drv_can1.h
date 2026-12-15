#ifndef DRV_CAN1_H
#define DRV_CAN1_H

#include <stdbool.h>
#include <stdint.h>

#define CAN1_NOMINAL_TARGET_BPS 500000UL

typedef enum {
    CAN_TEST_OK = 0,
    CAN_TEST_ERR_INIT_TIMEOUT = 1,
    CAN_TEST_ERR_TX_TIMEOUT = 2,
    CAN_TEST_ERR_RX_TIMEOUT = 3,
    CAN_TEST_ERR_MISMATCH = 4,
    CAN_TEST_ERR_BITRATE_TARGET = 5
} can_test_status_t;

typedef struct {
    bool rx_valid;
    bool loopback_payload_ok;
    bool target_bps_met;
    uint32_t tx_std_id;
    uint32_t rx_std_id;
    uint8_t dlc;
    uint8_t rx_data[8];
    uint32_t target_bps;
    uint32_t configured_bps;
} can_loopback_result_t;

can_test_status_t drv_can1_loopback_selftest(
    uint32_t apb1_hz,
    can_loopback_result_t *out_result,
    uint32_t timeout_ms
);

#endif /* DRV_CAN1_H */
