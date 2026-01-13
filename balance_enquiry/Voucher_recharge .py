from logger import logger
from common_utils import (
    config,
    frame_ussd_response,
    call_external_api,
)


class RunRecharge:
    def __init__(self):
        self.invalid_request = config.get('parse_request', 'invalid_request')

        cfg_bal = config["balance_enquiry"]
        self.xml_down_msg = cfg_bal.get("xml_down_msg")
        self.msisdn_min_length = cfg_bal.getint("msisdn_min_length")
        self.msisdn_min_len_msg = cfg_bal.get("msisdn_min_len_msg")
        self.msisdn_max_length = cfg_bal.getint('msisdn_max_length')

        _api_cfg = config["api"]
        self.mav_rech_url = _api_cfg.get("mav_rech_url")
        self.isofcmsisdn_url = _api_cfg.get("isofcmsisdn_url")
        self.carrierID = _api_cfg.get("carrierID")
        self.channel = _api_cfg.get("channel")
        self.transactionID = _api_cfg.get("transactionID")
        self.userName = _api_cfg.get("userName")
        self.userPassword = _api_cfg.get("userPassword")
        self.event = _api_cfg.get("event")
        self.messageID = _api_cfg.get("messageID")

        cfg_rec = config["run_recharge"]
        self.voucher_min_length = cfg_rec.getint("voucher_min_length")
        self.voucher_max_length = cfg_rec.getint("voucher_max_length")
        self.voucher_invalid_len_msg = cfg_rec.get("voucher_invalid_len_msg")

    
    async def _safe_api_call(self, url, payload, request_id, name):
        result, state, status_code = await call_external_api(request_id, url, payload)
        logger.info(f"[{request_id}] [{name}] API result: {result}, state={state}, status={status_code}")

        if not state or result.get("respStatus", "1") != "0":
            # logger.warning(f"[{request_id}] {name} API failed or invalid response")
            return None
        return result


    async def run_recharge(self, fields: dict, request_id: str):
        try:
            logger.info(f"[{request_id}] Recharge Fields: {fields}")

            # Validate DialogueId
            dialogue_id = fields.get("DialogueId")
            if dialogue_id and dialogue_id.isdigit() and int(dialogue_id) <= 0:
                logger.info(f"[{request_id}] Invalid Dialogue ID (less than or equal to 0)")
                return frame_ussd_response(self.invalid_request, fields)

            VoucherPin = fields.get('VoucherPin', '')
            msisdn = fields.get("MSISDN", "")
            
            # --- MSISDN validation ---
            if not msisdn.isdigit() or not (self.msisdn_min_length <= len(msisdn) <= self.msisdn_max_length):
                logger.info(f"[{request_id}] Invalid MSISDN.")
                return frame_ussd_response(self.msisdn_min_len_msg, fields)

            # --- Voucher PIN validation ---
            if not (self.voucher_min_length <= len(VoucherPin) <= self.voucher_max_length):
                logger.info(f"[{request_id}] Invalid Voucher PIN length: {len(VoucherPin)})")
                return frame_ussd_response(self.voucher_invalid_len_msg, fields)
            
            # Dealer/subscriber
            dealer_payload = {
                "carrierID": self.carrierID,
                "userName": self.userName,
                "userPassword": self.userPassword,
                "transactionID": self.transactionID,
                "channel": self.channel,
                "officeMSISDN": msisdn
            }
            validation = await self._safe_api_call(self.isofcmsisdn_url, dealer_payload, request_id, "Dealer Validation")
            if not validation:
                return frame_ussd_response(self.xml_down_msg, fields)
            
            if validation.get("respDescription") == "SUCCESS":
                logger.info(f"[{request_id}] It is Dealer number. So rejecting the flow.")
                return frame_ussd_response(self.xml_down_msg, fields)
            
            rec_payload = {
                "carrierID": self.carrierID,
                "channel": self.channel,
                "destmsisdn": msisdn,
                "event": self.event,
                "messageID": self.messageID,
                "srcmsisdn": msisdn,
                "transID": self.transactionID,
                "userName": self.userName,
                "userPassword": self.userPassword,
                "voucherPin": VoucherPin
            }
            result = await self._safe_api_call(
                    self.mav_rech_url, rec_payload, request_id, "MAV_RECHARGE"
            )
            if not result:
                return frame_ussd_response(self.xml_down_msg, fields)
            return frame_ussd_response(result.get('msg'), fields)
        
        except Exception as e:
            logger.exception(f"[{request_id}] Error in run_recharge: {e}")
            return frame_ussd_response(self.xml_down_msg, fields)
