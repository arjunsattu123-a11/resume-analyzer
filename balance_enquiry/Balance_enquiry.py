from logger import logger
from db_utils import DB
from common_utils import (
    config,
    connect_to_xml_engine,
    parse_xml_resp,
    frame_ussd_response,
    call_external_api,
    format_datetime
)

class BalanceEnquiry:
    def __init__(self):
        self.invalid_request = config.get('parse_request', 'invalid_request')

        _cfg = config["balance_enquiry"]
        self.msisdn_min_length = _cfg.getint("msisdn_min_length")
        self.msisdn_prefix = _cfg.get("msisdn_prefix")
        self.msisdn_max_length = _cfg.getint("msisdn_max_length")
        self.network_id = _cfg.getint("NetworkId")
        self.xml_down_msg = _cfg.get("xml_down_msg")
        self.msisdn_min_len_msg = _cfg.get("msisdn_min_len_msg")
        self.response_end_text = _cfg.get("response_end_text")
        self.xml_host = _cfg.get("xml_host")
        self.xml_port = _cfg.getint("xml_port")
        self.bss_ipaddress = _cfg.get("bss_ipaddress")
        self.bss_requestID = _cfg.get("bss_requestID")
        self.bss_accountid = _cfg.get("bss_accountid")
        self.bss_loginid = _cfg.get("bss_loginid")

        self.no_msg = _cfg.get("no_msg")
        self.bal_msg = _cfg.get("bal_msg")
        self.last_trans_msg = _cfg.get("last_trans_msg")
        self.validity_msg = _cfg.get("validity_msg")
        self.loyal_pts_msg = _cfg.get("loyal_pts_msg")

        self.db_config = {
            "host": _cfg.get("db_host"),
            "user": _cfg.get("db_user"),
            "password": _cfg.get("db_password"),
            "port": _cfg.getint("db_port"),
            "service": _cfg.get("db_service"),
            "cache_arr_varchar": _cfg.getboolean("cache_arr_varchar", fallback=False),
        }

        self.db = DB(**self.db_config)

        _api_cfg = config["api"]
        self.carrierID = _api_cfg.get("carrierID")
        self.channel = _api_cfg.get("channel")
        self.transactionID = _api_cfg.get("transactionID")
        self.userName = _api_cfg.get("userName")
        self.userPassword = _api_cfg.get("userPassword")
        self.msisdn_val_url = _api_cfg.get("msisdn_val_url")
        self.mav_bal_getsub_url = _api_cfg.get("mav_bal_getsub_url")
        self.mav_bal_lasttrans_url = _api_cfg.get("mav_bal_lasttrans_url")
        self.mav_bal_loyaltypts_url = _api_cfg.get("mav_bal_loyaltypts_url")


    async def _safe_api_call(self, url, payload, request_id, name):
        result, state, status_code = await call_external_api(request_id, url, payload)
        logger.info(f"[{request_id}] [{name}] API result: {result}, state={state}, status={status_code}")

        if not state or result.get("respStatus", "1") != "0":
            # logger.warning(f"[{request_id}] {name} API failed or invalid response")
            return None
        return result
    

    async def _get_loyalty_points(self, msisdn, request_id):
        try:
            query = "SELECT LOYALTY_POINTS FROM AMS_MT_LOYALTY_POINTS WHERE MSISDN_NO = :msisdn"
            result = self.db.execute_query(query, {"msisdn": msisdn})

            if result and result[0] is not None:
                logger.info(f"[{request_id}] Loyalty points for {msisdn}: {result[0]}")
                return result[0]
            elif result is None or not result:
                logger.info(f"[{request_id}] No record found for MSISDN {msisdn}. Returning None.")
                return None
            else:
                logger.info(f"[{request_id}] No loyalty points found for MSISDN {msisdn}. Returning empty.")
                return ""

        except Exception as e:
            logger.exception(f"[{request_id}] Error fetching loyalty points from DB: {e}")
            return ""
        
    
    async def _build_balance_response_text(self, msisdn, current_balance, last_call_charge,
                                           last_transaction, last_trans_time, loyal_points_text):
        def safe_float(value):
            try:
                return f"{float(value):.2f}"
            except (ValueError, TypeError):
                return "0.00"

        current_balance = safe_float(current_balance)
        last_call_charge = safe_float(last_call_charge)

        parts = []
        append = parts.append

        if self.no_msg.lower() != 'z':
            append(f"{self.no_msg} {msisdn}")

        if self.bal_msg.lower() != 'z':
            append(f"{self.bal_msg} RM {current_balance}")

        if self.last_trans_msg.lower() != 'z':
            append(f"{self.last_trans_msg} {last_transaction}")

        append(f"RM {last_call_charge} {last_trans_time}")

        if self.validity_msg.lower() != 'z':
            append(self.validity_msg)

        if self.loyal_pts_msg.lower() != 'z':
            append(f"{self.loyal_pts_msg} {loyal_points_text}")

        append(self.response_end_text)
        return " ".join(parts)


    async def parse_xml_success_response(self, msisdn, success_response, request_id):
        logger.info(f"[{request_id}] Success response from XML Engine: {success_response}")

        last_call_charge = success_response.get('LastCallCharge', 0)
        last_transaction = success_response.get('LastTransaction', '')
        last_trans_time = format_datetime(success_response.get('LastTransactionTimestamp', ''))

        current_balance = success_response.get('CurrentBalance', 0)
        points = await self._get_loyalty_points(msisdn, request_id)

        if points is None:
            return self.invalid_request
        loyal_points_text = f"{points} Pts." if points else "Pts."

        return await self._build_balance_response_text(
            msisdn, current_balance, last_call_charge,
            last_transaction, last_trans_time, loyal_points_text
        )


    async def parse_mav_success_response(self, msisdn, getsub_res, lasttrans_res, loyaltypts_res, request_id):
        logger.info(f"[{request_id}] Success response from MAV Engine: {getsub_res}, {lasttrans_res}, {loyaltypts_res}")

        txn = (lasttrans_res.get("transactions") or [{}])[0]
        last_call_charge = txn.get("amount", 0)
        last_transaction = txn.get("serviceType", "")
        last_trans_time = txn.get("date", "")

        current_balance = getsub_res.get('balance', 0)
        with_points = loyaltypts_res.get('with_points')
        loyal_points_text = f"{with_points} Pts." if with_points else "Pts."

        return await self._build_balance_response_text(
            msisdn, current_balance, last_call_charge,
            last_transaction, last_trans_time, loyal_points_text
        )
    

    async def handle_second_request(self, msisdn, fields, request_id):
        second_request_xml = (
            f"<GetSubscriberInfoRequest>"
            f"<IPAddress>{self.bss_ipaddress}</IPAddress>"
            f"<RequestID>{self.bss_requestID}</RequestID>"
            f"<NetworkID>{self.network_id}</NetworkID>"
            f"<!--OR<AccountID>{self.bss_accountid}</AccountID>-->"
            f"<MSISDN>{msisdn}</MSISDN>"
            f"<LoginId>{self.bss_loginid}</LoginId><VMS>Y</VMS>"
            f"<RequestFrom>USSD</RequestFrom></GetSubscriberInfoRequest>"
        )

        logger.info(f"[{request_id}] Sending second XML request: {second_request_xml}")
        resp = await connect_to_xml_engine(self.xml_host, self.xml_port, second_request_xml, request_id)
        resp = resp or ""

        if not resp or resp == "Error":
            logger.info(f"[{request_id}] Invalid request (Only Error from XML engine)")
            return frame_ussd_response(self.xml_down_msg, fields)

        if "<Success>" in resp:
            parsed = parse_xml_resp(resp)
            text = await self.parse_xml_success_response(msisdn, parsed, request_id)
            return frame_ussd_response(text, fields)

        err_fields = parse_xml_resp(resp)
        logger.info(f"[{request_id}] Invalid request (Error from XML engine)")
        return frame_ussd_response(err_fields.get("ErrorMessage", self.xml_down_msg), fields)
    

    async def check_balance_enquiry(self, fields, request_id):
        try:
            logger.info(f"[{request_id}] Balance Enquiry Fields: {fields}")

            # Validate DialogueId
            dialogue_id = fields.get("DialogueId")
            if dialogue_id and dialogue_id.isdigit() and int(dialogue_id) <= 0:
                logger.info(f"[{request_id}] Invalid Dialogue ID (less than or equal to 0)")
                return frame_ussd_response(self.invalid_request, fields)

            msisdn = fields.get("MSISDN", "")
            if not msisdn.isdigit():
                logger.info(f"[{request_id}] Invalid MSISDN (Not digit)")
                return frame_ussd_response(self.invalid_request, fields)
            
            if len(msisdn) < self.msisdn_min_length:
                logger.info(f"[{request_id}] Invalid MSISDN (less than minimum length)")
                return frame_ussd_response(self.msisdn_min_len_msg, fields)
            
            validation_payload = {
                "carrierID": self.carrierID,
                "channel": self.channel,
                "msisdn": msisdn,
                "transactionID": self.transactionID,
                "userName": self.userName,
                "userPassword": self.userPassword,
            }
            validation = await self._safe_api_call(self.msisdn_val_url, validation_payload, request_id, "MSISDN Validation")
            if not validation:
                return frame_ussd_response(self.xml_down_msg, fields)
            
            if validation.get("status"):
                logger.info(f"[{request_id}] It is MAV number")

                if len(msisdn) > self.msisdn_max_length:
                    logger.info(f"[{request_id}] Invalid MSISDN (greater than maximum length)")
                    return frame_ussd_response(self.invalid_request, fields)
                
                # First API
                getsub_res = await self._safe_api_call(
                    self.mav_bal_getsub_url, validation_payload, request_id, "MAV Balance Getsub"
                )
                if not getsub_res:
                    return frame_ussd_response(self.xml_down_msg, fields)
                
                # Second API
                mav_bal_lasttrans_payload = {
                    "carrierID": self.carrierID,
                    "userName": self.userName,
                    "userPassword": self.userPassword,
                    "transactionID": self.transactionID,
                    "channel": self.channel,
                    "msisdn": msisdn,
                    "count": "1"
                }
                lasttrans_res = await self._safe_api_call(
                    self.mav_bal_lasttrans_url, mav_bal_lasttrans_payload, request_id, "MAV Balance LastTrans"
                )
                if not lasttrans_res:
                    lasttrans_res = {}

                # Third API
                mav_bal_loyaltypts_payload = {
                    "carrierID": self.carrierID,
                    "channel": self.channel,
                    "userName": self.userName,
                    "userPassword": self.userPassword,
                    "transactionID": self.transactionID,
                    "msisdn": msisdn
                }
                loyaltypts_res = await self._safe_api_call(
                    self.mav_bal_loyaltypts_url, mav_bal_loyaltypts_payload, request_id, "MAV Balance Loyality pts"
                )
                if not loyaltypts_res:
                    loyaltypts_res = {}
                
                text = await self.parse_mav_success_response(msisdn, getsub_res, lasttrans_res, loyaltypts_res, request_id)
                return frame_ussd_response(text, fields)
            
            else:
                logger.info(f"[{request_id}] It is XIUS number")

                if self.msisdn_prefix and msisdn.startswith(self.msisdn_prefix):
                    msisdn = msisdn[len(self.msisdn_prefix):]
                    logger.info(f"[{request_id}] After prefix trim: {msisdn}")

                if len(msisdn) > self.msisdn_max_length:
                    logger.info(f"[{request_id}] Invalid MSISDN (greater than maximum length)")
                    return frame_ussd_response(self.invalid_request, fields)

                first_xml = (
                    f"<GetSubscriberInfoRequest>"
                    f"<NetworkID>{self.network_id}</NetworkID>"
                    f"<MSISDN>{msisdn}</MSISDN>"
                    f"</GetSubscriberInfoRequest>"
                )
                logger.info(f"[{request_id}] Sending first XML request: {first_xml}")
                resp = await connect_to_xml_engine(self.xml_host, self.xml_port, first_xml, request_id)
                resp = resp or ""

                if not resp or resp == "Error":
                    logger.info(f"[{request_id}] Invalid request (Only Error from XML engine)")
                    return frame_ussd_response(self.xml_down_msg, fields)

                if "<Success>" in resp:
                    return await self.handle_second_request(msisdn, fields, request_id)

                err_fields = parse_xml_resp(resp)
                logger.info(f"[{request_id}] Invalid request (Error from XML engine)")
                return frame_ussd_response(err_fields.get("ErrorMessage", self.xml_down_msg), fields)

        except Exception as e:
            logger.exception(f"[{request_id}] Error in check_balance_enquiry: {e}")
            return frame_ussd_response(self.xml_down_msg, fields)
