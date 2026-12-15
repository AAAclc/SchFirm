#include <stddef.h>
#include "drv_can1.h"
#include "bsp_dock_v2.h"
#ifdef SCHFIRM_HOST_TEST
#include "mock_stm32f1xx.h"
#else
#include "stm32f1xx.h"
#endif

can_test_status_t drv_can1_loopback_selftest(
    uint32_t apb1_hz,
    can_loopback_result_t *out_result,
    uint32_t timeout_ms
)
{
    const uint32_t std_id = 0x321UL;
    const uint32_t tdl = 0x44332211UL;
    const uint32_t tdh = 0x88776655UL;

    /* P0-4e & S11: Always zero-initialize result & separate loopback data from bitrate verification */
    if (out_result != NULL) {
        out_result->rx_valid = false;
        out_result->loopback_payload_ok = false;
        out_result->target_bps_met = false;
        out_result->tx_std_id = std_id;
        out_result->rx_std_id = 0U;
        out_result->dlc = 0U;
        for (uint8_t i = 0U; i < 8U; i++) {
            out_result->rx_data[i] = 0U;
        }
        out_result->target_bps = CAN1_NOMINAL_TARGET_BPS;
        out_result->configured_bps = 0U;
    }

    RCC->APB2ENR |= RCC_APB2ENR_IOPBEN | RCC_APB2ENR_AFIOEN;
    RCC->APB1ENR |= RCC_APB1ENR_CAN1EN;

    /* PB8 (CAN_RX, remap1): input pull-up; PB9 (CAN_TX, remap1): AF push-pull 50 MHz */
    GPIOB->CRH &= ~(GPIO_CRH_MODE8 | GPIO_CRH_CNF8 | GPIO_CRH_MODE9 | GPIO_CRH_CNF9);
    GPIOB->CRH |= GPIO_CRH_CNF8_1 | GPIO_CRH_MODE9 | GPIO_CRH_CNF9_1;
    GPIOB->BSRR = GPIO_BSRR_BS8;

    /* Enter CAN init mode with bounded timeout */
    CAN1->MCR &= ~CAN_MCR_SLEEP;
    CAN1->MCR |= CAN_MCR_INRQ;
#ifdef SCHFIRM_HOST_TEST
    mock_can1_on_mcr_write();
#endif
    uint32_t start = bsp_millis();
    while ((CAN1->MSR & CAN_MSR_INAK) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return CAN_TEST_ERR_INIT_TIMEOUT;
        }
    }

    /* 500 kbps nominal with 12 TQ (SYNC=1, BS1=9, BS2=2): prescaler = apb1_hz / (500000 * 12) */
    uint32_t brp = apb1_hz / 6000000UL;
    if (brp == 0U) {
        brp = 1U;
    }
    CAN1->BTR = CAN_BTR_LBKM | CAN_BTR_SILM |
                (0U << CAN_BTR_SJW_Pos) |
                (1U << CAN_BTR_TS2_Pos) |
                (8U << CAN_BTR_TS1_Pos) |
                ((brp - 1U) & CAN_BTR_BRP);

    /* S11: Derive configured bitrate back from actual CAN1->BTR register fields and apb1_hz */
    uint32_t btr_reg = CAN1->BTR;
    uint32_t brp_actual = (btr_reg & CAN_BTR_BRP) + 1UL;
    uint32_t ts1_tq = ((btr_reg & CAN_BTR_TS1) >> CAN_BTR_TS1_Pos) + 1UL;
    uint32_t ts2_tq = ((btr_reg & CAN_BTR_TS2) >> CAN_BTR_TS2_Pos) + 1UL;
    uint32_t bit_tq = 1UL + ts1_tq + ts2_tq;
    uint32_t denom = brp_actual * bit_tq;
    uint32_t cfg_bps = (denom > 0U) ? (apb1_hz / denom) : 0U;
    bool exact_target = (denom > 0U) &&
                        (cfg_bps == CAN1_NOMINAL_TARGET_BPS) &&
                        ((apb1_hz % denom) == 0U);
    if (out_result != NULL) {
        out_result->configured_bps = cfg_bps;
        out_result->target_bps_met = exact_target;
    }

    /* Configure Filter 0 to accept all standard IDs into FIFO0 */
    CAN1->FMR |= CAN_FMR_FINIT;
    CAN1->FA1R &= ~CAN_FA1R_FACT0;
    CAN1->FS1R |= CAN_FS1R_FSC0;
    CAN1->FM1R &= ~CAN_FM1R_FBM0;
    CAN1->FFA1R &= ~CAN_FFA1R_FFA0;
    CAN1->sFilterRegister[0].FR1 = 0U;
    CAN1->sFilterRegister[0].FR2 = 0U;
    CAN1->FA1R |= CAN_FA1R_FACT0;
    CAN1->FMR &= ~CAN_FMR_FINIT;

    /* Leave init mode */
    CAN1->MCR &= ~CAN_MCR_INRQ;
#ifdef SCHFIRM_HOST_TEST
    mock_can1_on_mcr_write();
#endif
    start = bsp_millis();
    while ((CAN1->MSR & CAN_MSR_INAK) != 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return CAN_TEST_ERR_INIT_TIMEOUT;
        }
    }

    /* Transmit known 8-byte test frame on Mailbox 0 */
    start = bsp_millis();
    while ((CAN1->TSR & CAN_TSR_TME0) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return CAN_TEST_ERR_TX_TIMEOUT;
        }
    }
    CAN1->sTxMailBox[0].TDTR = 8U;
    CAN1->sTxMailBox[0].TDLR = tdl;
    CAN1->sTxMailBox[0].TDHR = tdh;
    CAN1->sTxMailBox[0].TIR = (std_id << CAN_TI0R_STID_Pos) | CAN_TI0R_TXRQ;
#ifdef SCHFIRM_HOST_TEST
    mock_can1_on_txrq();
#endif

    /* Wait for FIFO0 pending message */
    start = bsp_millis();
    while ((CAN1->RF0R & CAN_RF0R_FMP0) == 0U) {
        if ((bsp_millis() - start) >= timeout_ms) {
            return CAN_TEST_ERR_RX_TIMEOUT;
        }
    }

    uint32_t rx_id = (CAN1->sFIFOMailBox[0].RIR >> CAN_RI0R_STID_Pos) & 0x7FFUL;
    uint8_t rx_dlc = (uint8_t)(CAN1->sFIFOMailBox[0].RDTR & 0x0FU);
    uint32_t rdl = CAN1->sFIFOMailBox[0].RDLR;
    uint32_t rdh = CAN1->sFIFOMailBox[0].RDHR;
    CAN1->RF0R |= CAN_RF0R_RFOM0;

    bool payload_ok = (rx_id == std_id) && (rx_dlc == 8U) && (rdl == tdl) && (rdh == tdh);
    if (out_result != NULL) {
        out_result->rx_valid = true;
        out_result->loopback_payload_ok = payload_ok;
        out_result->rx_std_id = rx_id;
        out_result->dlc = rx_dlc;
        for (uint8_t i = 0U; i < 4U; i++) {
            out_result->rx_data[i] = (uint8_t)((rdl >> (i * 8U)) & 0xFFU);
            out_result->rx_data[i + 4U] = (uint8_t)((rdh >> (i * 8U)) & 0xFFU);
        }
    }

    if (!payload_ok) {
        return CAN_TEST_ERR_MISMATCH;
    }
    if (!exact_target) {
        return CAN_TEST_ERR_BITRATE_TARGET;
    }
    return CAN_TEST_OK;
}
