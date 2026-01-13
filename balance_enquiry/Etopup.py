import datetime
from logger import logger
from common_utils import (
    config,
    call_external_api,
)

class Etopup:
    def __init__(self):
        self.invalid_request = config.get("parse_request", "invalid_request")

        api_cfg = config["api"]
        self.dealer_to_sub = api_cfg.get("dealer_to_sub")
        self.isofcmsisdn_url = api_cfg.get("isofcmsisdn_url")
        self.carrierID = api_cfg.get("carrierID")
        self.channel = api_cfg.get("channel")
        self.transactionID = api_cfg.get("transactionID")
        self.userName = api_cfg.get("userName")
        self.userPassword = api_cfg.get("userPassword")
        self.messageID = api_cfg.get("messageID")

        bal_cfg = config["balance_enquiry"]
        self.xml_down_msg = bal_cfg.get("xml_down_msg")
        self.msisdn_min_length = bal_cfg.getint("msisdn_min_length")
        self.msisdn_min_len_msg = bal_cfg.get("msisdn_min_len_msg")
        self.msisdn_max_length = bal_cfg.getint("msisdn_max_length")

        etopup_cfg = config["etopup"]
        self.transfer_msg = etopup_cfg.get("transfer_msg", "Transfer")
        self.rm_msg = etopup_cfg.get("rm_msg", "RM")
        self.to_msg = etopup_cfg.get("to_msg", "to")
        self.confirm_display_txt = etopup_cfg.get("confirm_display_txt", "Confirm")
        self.cancel_display_txt = etopup_cfg.get("cancel_display_txt", "Cancel")
        self.cancel_msg = etopup_cfg.get("cancel_msg", "Transaction cancelled by user")
        self.wrong_input_msg = etopup_cfg.get("wrong_input_msg", "Invalid option")

        self.transaction_map = {}

    def _build_response(
        self, page_id, msisdn, dialogue_id,
        page_text_header="", page_menu="", page_instruction="", terminate_flag="N"
    ):
        return (
            f"<USSDResponse>"
            f"<PageId>{page_id}</PageId>"
            f"<MSISDN>{msisdn}</MSISDN>"
            f"<SessionId></SessionId>"
            f"<PageTextHeader>{page_text_header}</PageTextHeader>"
            f"<PageMenu>{page_menu}</PageMenu>"
            f"<PageInstruction>{page_instruction}</PageInstruction>"
            f"<DialogueId>{dialogue_id}</DialogueId>"
            f"<TerminateFlag>{terminate_flag}</TerminateFlag>"
            f"</USSDResponse>"
        )

    async def _safe_api_call(self, url, payload, request_id, name):
        result, state, status_code = await call_external_api(request_id, url, payload)
        logger.info(f"[{request_id}] [{name}] API result={result}, state={state}, status={status_code}")

        if not state or result.get("respStatus", "1") != "0":
            # logger.warning(f"[{request_id}] {name} API failed or returned invalid response.")
            return None
        return result

    async def etopup(self, fields, request_id):
        try:
            logger.info(f"[{request_id}] ETOPUP Fields: {fields}")

            msisdn = fields.get("MSISDN", "").strip()
            page_id = fields.get("PageId", "").strip()
            user_input_option = fields.get("UserInputOption", "").strip()
            user_input_text = fields.get("UserInputText", "").strip()
            dialogue_id = fields.get("DialogueId", "").strip()

            # Validate DialogueId
            if dialogue_id and dialogue_id.isdigit() and int(dialogue_id) <= 0:
                logger.info(f"[{request_id}] Invalid Dialogue ID (less than or equal to 0)")
                return self._build_response(
                    page_id="1", msisdn=msisdn,
                    page_instruction=self.invalid_request,
                    dialogue_id=dialogue_id, terminate_flag="Y"
                )

            # INITIAL REQUEST FLOW (No PageId)
            if not page_id:
                # Validate source MSISDN
                if not msisdn.isdigit() or not (self.msisdn_min_length <= len(msisdn) <= self.msisdn_max_length):
                    logger.info(f"[{request_id}] Invalid source MSISDN: {msisdn}")
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.msisdn_min_len_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                # Validate input format
                if "*" not in user_input_text:
                    logger.info(f"[{request_id}] Invalid input format: expected <dest>*<amount>")
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.msisdn_min_len_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                try:
                    dest_msisdn, amount = map(str.strip, user_input_text.split("*", 1))
                except ValueError:
                    logger.info(f"[{request_id}] Failed to parse input text: {user_input_text}")
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.msisdn_min_len_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                # Validate destination MSISDN
                if not dest_msisdn.isdigit() or not (self.msisdn_min_length <= len(dest_msisdn) <= self.msisdn_max_length):
                    logger.info(f"[{request_id}] Invalid destination MSISDN: {dest_msisdn}")
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.msisdn_min_len_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                # Dealer/subscriber for A-party number
                a_dealer_payload = {
                    "carrierID": self.carrierID,
                    "userName": self.userName,
                    "userPassword": self.userPassword,
                    "transactionID": self.transactionID,
                    "channel": self.channel,
                    "officeMSISDN": msisdn
                }
                validation = await self._safe_api_call(self.isofcmsisdn_url, a_dealer_payload, request_id, "A-Party Dealer Validation")
                if not validation or validation.get("respDescription") != "SUCCESS":
                    logger.info(f"[{request_id}] A-party not dealer or validation failed.")
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.xml_down_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                # Dealer/subscriber for B-party number
                b_dealer_payload = {
                    "carrierID": self.carrierID,
                    "userName": self.userName,
                    "userPassword": self.userPassword,
                    "transactionID": self.transactionID,
                    "channel": self.channel,
                    "officeMSISDN": dest_msisdn
                }
                b_validation = await self._safe_api_call(self.isofcmsisdn_url, b_dealer_payload, request_id, "B-Party Dealer Validation")
                if not b_validation or b_validation.get("respDescription") == "SUCCESS":
                    logger.info(f"[{request_id}] B-party is Dealer or validation failed.")
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.xml_down_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                # Finally, DtoC
                self.transaction_map[msisdn] = {"dest_msisdn": dest_msisdn, "amount": amount}
                confirm_text = (
                    f"{self.transfer_msg} {self.rm_msg} {amount} {self.to_msg} {dest_msisdn}\n"
                    f"1. {self.confirm_display_txt}\n"
                    f"2. {self.cancel_display_txt}"
                )
                return self._build_response(
                    page_id="1", msisdn=msisdn,
                    page_menu=confirm_text,
                    dialogue_id=dialogue_id, terminate_flag="N"
                )

            # CONFIRMATION PAGE FLOW
            elif page_id == "1":
                try:                    
                    if user_input_option == "1":
                        txn = self.transaction_map.get(msisdn)
                        if not txn:
                            logger.info(f"[{request_id}] No transaction found im map(session expired).")
                            return self._build_response(
                                page_id="2", msisdn=msisdn,
                                page_instruction=self.xml_down_msg,
                                dialogue_id=dialogue_id, terminate_flag="Y"
                            )
                        
                        dest_msisdn = txn["dest_msisdn"]
                        amount = txn["amount"]

                        rec_payload = {
                            "channel": self.channel,
                            "srcmsisdn": msisdn,
                            "messageID": self.messageID,
                            "destMSISDN": dest_msisdn,
                            "transAmount": amount,
                            "transID": self.transactionID,
                            "carrierID": self.carrierID,
                            "userName": self.userName,
                            "userPassword": self.userPassword
                        }
                        result = await self._safe_api_call(self.dealer_to_sub, rec_payload, request_id, "Dealer-to-Sub Transfer")
                        if not result:
                            logger.info(f"[{request_id}] Dealer-to-Sub Transfer API failed.")
                            return self._build_response(
                                page_id="2", msisdn=msisdn,
                                page_instruction=self.xml_down_msg,
                                dialogue_id=dialogue_id, terminate_flag="Y"
                            )

                        return self._build_response(
                            page_id="2", msisdn=msisdn,
                            page_instruction=result.get("msg", self.xml_down_msg),
                            dialogue_id=dialogue_id, terminate_flag="Y"
                        )

                    elif user_input_option == "2":
                        # Cancel transaction
                        logger.info(f"[{request_id}] User cancelled the transaction.")
                        return self._build_response(
                            page_id="2", msisdn=msisdn,
                            page_instruction=self.cancel_msg,
                            dialogue_id=dialogue_id, terminate_flag="Y"
                        )

                    else:
                        # Invalid input
                        logger.info(f"[{request_id}] Wrong input option entered: {user_input_option}")
                        return self._build_response(
                            page_id="2", msisdn=msisdn,
                            page_instruction=self.wrong_input_msg,
                            dialogue_id=dialogue_id, terminate_flag="Y"
                        )

                finally:
                    self.transaction_map.pop(msisdn, None)

            # INVALID PAGE FLOW
            else:
                logger.info(f"[{request_id}] Invalid PageId: {page_id}")
                return self._build_response(
                    page_id="1", msisdn=msisdn,
                    page_instruction=self.xml_down_msg,
                    dialogue_id=dialogue_id, terminate_flag="Y"
                )

        except Exception as e:
            logger.exception(f"[{request_id}] Error in E-Topup flow: {e}")
            return self._build_response(
                page_id="1", msisdn=fields.get("MSISDN", ""),
                page_instruction=self.xml_down_msg,
                dialogue_id=fields.get("DialogueId", ""), terminate_flag="Y"
            )
