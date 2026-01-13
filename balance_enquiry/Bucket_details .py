from logger import logger
from db_utils import DB
from common_utils import (
    config,
    call_external_api,
    format_date
)

class Bucketdetails:
    def __init__(self):
        self.invalid_request = config.get("parse_request", "invalid_request")
        self.wrong_input_msg = config.get("etopup", "wrong_input_msg", fallback="Invalid option")

        cfg = config["balance_enquiry"]
        self.msisdn_min_length = cfg.getint("msisdn_min_length")
        self.msisdn_min_len_msg = cfg.get("msisdn_min_len_msg")
        self.xml_down_msg = cfg.get("xml_down_msg")
        self.network_id = cfg.getint("NetworkId")
        self.msisdn_max_length = cfg.getint("msisdn_max_length")

        api_cfg = config["api"]
        self.msisdn_val_url = api_cfg.get("msisdn_val_url")
        self.carrierID = api_cfg.get("carrierID")
        self.channel = api_cfg.get("channel")
        self.transactionID = api_cfg.get("transactionID")
        self.userName = api_cfg.get("userName")
        self.userPassword = api_cfg.get("userPassword")

        bk_cfg = config["bucket_details"]
        self.db_config = {
            "host": bk_cfg.get("db_host"),
            "user": bk_cfg.get("db_user"),
            "password": bk_cfg.get("db_password"),
            "port": bk_cfg.getint("db_port"),
            "service": bk_cfg.get("db_service"),
            "cache_arr_varchar": bk_cfg.getboolean("cache_arr_varchar", fallback=False),
        }
        self.db = DB(**self.db_config)
        
        self.more_option_msg = bk_cfg.get("more_option_msg")
        self.no_records_msg = bk_cfg.get("no_records_msg")
        self.m_CallRateDisplay = bk_cfg.get("m_CallRateDisplay")
        self.m_VoiceBktName = bk_cfg.get("m_VoiceBktName")
        self.m_SmsBktName = bk_cfg.get("m_SmsBktName")
        self.m_DataBktName = bk_cfg.get("m_DataBktName")
        self.m_MmsBktName = bk_cfg.get("m_MmsBktName")
        self.m_GlobalBktName = bk_cfg.get("m_GlobalBktName")
        
        self.sVoiceUnlimitedBktName = bk_cfg.get("sVoiceUnlimitedBktName")
        self.sVoiceUnlimitedMsg = bk_cfg.get("sVoiceUnlimitedMsg")
        self.sDataUnlimitedBktName = bk_cfg.get("sDataUnlimitedBktName")
        self.sDataUnlimitedMsg = bk_cfg.get("sDataUnlimitedMsg")

        self.m_ValPrefix = bk_cfg.get("m_ValPrefix")
        self.m_AmtBktPrefix = bk_cfg.get("m_AmtBktPrefix")
        self.m_ExpDatePrefix = bk_cfg.get("m_ExpDatePrefix")
        self.seperator = bk_cfg.get("seperator")

        self.m_TimeBktSufix = bk_cfg.get("m_TimeBktSufix")
        self.m_CallBktSufix = bk_cfg.get("m_CallBktSufix")
        self.m_SmsBktSufix = bk_cfg.get("m_SmsBktSufix")
        self.m_DataBktSufix = bk_cfg.get("m_DataBktSufix")
        self.m_MmsBktSufix = bk_cfg.get("m_MmsBktSufix")
        
        self.case_handlers = {
            11: self._handler1,
            12: self._handler2,
            15: self._handler3,
            21: self._handler4,
            23: self._handler5,
            31: self._handler6,
            34: self._handler7,
            41: self._handler8,
            43: self._handler9,
            51: self._handler10
        }
        self.session_map = {}

    async def _safe_api_call(self, url: str, payload: dict, request_id: str, name: str):
        result, state, status_code = await call_external_api(request_id, url, payload)
        logger.info(f"[{request_id}] {name} API result: {result}, state={state}, status={status_code}")

        if not state or result.get("respStatus", "1") != "0":
            # logger.warning(f"[{request_id}] {name} API failed or invalid response")
            return None
        return result
    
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

    def format_buckets(self, bucket_names, bucket_types, bucket_values, bucket_exp_dates):
        output = [self.m_CallRateDisplay]

        for idx, btype in enumerate(bucket_types):
            try:
                case_type = int(btype.strip())
                handler = self.case_handlers.get(case_type, self._default_handler)

                formatted = '#' + handler(
                    bucket_name=bucket_names[idx].strip(),
                    bucket_value=bucket_values[idx].strip()
                )
                exp_date = format_date(bucket_exp_dates[idx])
                formatted += f"{self.seperator}{self.m_ExpDatePrefix}{exp_date}"
                output.append(formatted)

            except Exception as e:
                logger.error(f"Error processing bucket index {idx}: {e}")

        return "".join(output)
    
    def _paginate_buckets(self, formatted_buckets: list, max_len: int):
        """Paginate bucket lines ensuring each page is <= max_len characters."""
        pages = []
        current_page = ""
        for line in formatted_buckets:
            add_len = len(line) + (1 if current_page else 0)

            if len(current_page) + add_len + len(self.more_option_msg) >= max_len:
                pages.append(current_page.strip())
                current_page = line
            else:
                if current_page:
                    current_page += "\n" + line
                else:
                    current_page = line
        if current_page:
            pages.append(current_page.strip())
        return pages

    async def bucket_details(self, fields: dict, request_id: str):
        try:
            logger.info(f"[{request_id}] BucketDetails Fields: {fields}")

            msisdn = fields.get("MSISDN", "").strip()
            page_id = fields.get("PageId", "").strip()
            user_input_option = fields.get("UserInputOption", "").strip()
            dialogue_id = fields.get("DialogueId", "").strip()

            # Validate DialogueId
            if dialogue_id and dialogue_id.isdigit() and int(dialogue_id) <= 0:
                logger.info(f"[{request_id}] Invalid Dialogue ID (less than or equal to 0)")
                return self._build_response(
                    page_id="0", msisdn=msisdn,
                    page_instruction=self.msisdn_min_len_msg,
                    dialogue_id=dialogue_id, terminate_flag="Y"
                )

            # Validate MSISDN
            if not msisdn.isdigit() or not (self.msisdn_min_length <= len(msisdn) <= self.msisdn_max_length):
                logger.info(f"[{request_id}] Invalid MSISDN: {msisdn}")
                return self._build_response(
                    page_id="0", msisdn=msisdn,
                    page_instruction=self.msisdn_min_len_msg,
                    dialogue_id=dialogue_id, terminate_flag="Y"
                )

            # INITIAL REQUEST (no PageId)
            if not page_id:
                logger.info(f"[{request_id}] Initial bucket details request for {msisdn}")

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
                    return self._build_response(
                        page_id="1", msisdn=msisdn,
                        page_instruction=self.xml_down_msg,
                        dialogue_id=dialogue_id, terminate_flag="Y"
                    )

                if not validation.get("status"):
                    logger.info(f"[{request_id}] It is MAV number")
                    ### Pending API logic

                else:
                    logger.info(f"[{request_id}] It is XIUS number")
                    result = self.db.call_pro_vas_get_bucketbalance(msisdn, self.network_id)
                    logger.info(f"[{request_id}] DB Proc res: {result}")

                    error_code = result.get("error_code")
                    array_count = result.get("array_count")

                    # --- Case 1: Error from DB or None array count ---
                    if error_code != 0 or array_count is None:
                        logger.warning(f"[{request_id}] DB returned error or invalid response")
                        return self._build_response(
                            page_id="1",
                            msisdn=msisdn,
                            page_instruction=self.xml_down_msg,
                            dialogue_id=dialogue_id,
                            terminate_flag="Y"
                        )
                    
                    # --- Case 2: No buckets found ---
                    if array_count == 0:
                        logger.info(f"[{request_id}] No buckets found for MSISDN: {msisdn}")
                        return self._build_response(
                            page_id="1",
                            msisdn=msisdn,
                            page_instruction=self.no_records_msg,
                            dialogue_id=dialogue_id,
                            terminate_flag="Y"
                        )

                    formatted_output = self.format_buckets(
                        result["bucket_names"],
                        result["bucket_applicable"],
                        result["bucket_values"],
                        result["expiry_dates"]
                    )

                    lines = formatted_output.strip().split("#")
                    lines = [l.strip() for l in lines if l.strip()]

                    pages = self._paginate_buckets(lines, 139)

                    first_page = pages.pop(0)
                    if pages:
                        page_text = f"{first_page}\n{self.more_option_msg}"
                        terminate_flag = "N"
                    else:
                        page_text = first_page
                        terminate_flag = "Y"

                    self.session_map[msisdn] = pages  # remaining pages
                    logger.info(f"[{request_id}] Remaining Pages after first page remove for {msisdn}: {pages}")

                    return self._build_response(
                        page_id="1",
                        msisdn=msisdn,
                        page_instruction=page_text,
                        dialogue_id=dialogue_id,
                        terminate_flag=terminate_flag
                    )

            # SUBSEQUENT PAGE REQUEST
            else:
                if user_input_option == "1":
                    remaining_pages = self.session_map.get(msisdn)
                    if not remaining_pages:
                        return self._build_response(
                            page_id=str(int(page_id) + 1),
                            msisdn=msisdn,
                            page_instruction=self.invalid_request,
                            dialogue_id=dialogue_id,
                            terminate_flag="Y"
                        )

                    next_page = remaining_pages.pop(0)
                    if remaining_pages:
                        page_text = f"{next_page}\n{self.more_option_msg}"
                        terminate_flag = "N"
                    else:
                        page_text = next_page
                        terminate_flag = "Y"

                    self.session_map[msisdn] = remaining_pages
                    logger.info(f"[{request_id}] Remaining Pages for {msisdn}: {remaining_pages}")
                    return self._build_response(
                        page_id=str(int(page_id) + 1),
                        msisdn=msisdn,
                        page_instruction=page_text,
                        dialogue_id=dialogue_id,
                        terminate_flag=terminate_flag
                    )
                else:
                    logger.info(f"[{request_id}] Invalid option or expired session for {msisdn}")
                    return self._build_response(
                        page_id=str(int(page_id) + 1),
                        msisdn=msisdn,
                        page_instruction=self.wrong_input_msg,
                        dialogue_id=dialogue_id,
                        terminate_flag="Y"
                    )

        except Exception as e:
            logger.exception(f"[{request_id}] Error in BucketDetails flow: {e}")
            return self._build_response(
                page_id="1", msisdn=fields.get("MSISDN", ""),
                page_instruction=self.xml_down_msg,
                dialogue_id=fields.get("DialogueId", ""), terminate_flag="Y"
            )
        
    def _handler1(self, bucket_name, bucket_value):
        if bucket_name == self.sVoiceUnlimitedBktName:
            return f"{self.m_VoiceBktName}{self.seperator}{self.sVoiceUnlimitedMsg}"
        return f"{self.m_VoiceBktName}{self.seperator}{self.m_ValPrefix}{self.m_AmtBktPrefix}{bucket_value}"

    def _handler2(self, bucket_name, bucket_value):
        if bucket_name == self.sVoiceUnlimitedBktName:
            return f"{self.m_VoiceBktName}{self.seperator}{self.sVoiceUnlimitedMsg}"
        return f"{self.m_VoiceBktName}{self.seperator}{self.m_ValPrefix}{bucket_value}{self.m_TimeBktSufix}"

    def _handler3(self, bucket_name, bucket_value):
        if bucket_name == self.sVoiceUnlimitedBktName:
            return f"{self.m_VoiceBktName}{self.seperator}{self.sVoiceUnlimitedMsg}"
        return f"{self.m_VoiceBktName}{self.seperator}{self.m_ValPrefix}{bucket_value}{self.m_CallBktSufix}"
    
    def _handler4(self, _, bucket_value):
        return f"{self.m_SmsBktName}{self.seperator}{self.m_ValPrefix}{self.m_AmtBktPrefix}{bucket_value}"

    def _handler5(self, _, bucket_value):
        return f"{self.m_SmsBktName}{self.seperator}{self.m_ValPrefix}{bucket_value}{self.m_SmsBktSufix}"

    def _handler6(self, bucket_name, bucket_value):
        if bucket_name == self.sDataUnlimitedBktName:
            return f"{self.m_DataBktName}{self.seperator}{self.sDataUnlimitedMsg}"
        return f"{self.m_DataBktName}{self.seperator}{self.m_ValPrefix}{self.m_AmtBktPrefix}{bucket_value}"

    def _handler7(self, bucket_name, bucket_value):
        if bucket_name == self.sDataUnlimitedBktName:
            return f"{self.m_DataBktName}{self.seperator}{self.sDataUnlimitedMsg}"
        return f"{self.m_DataBktName}{self.seperator}{self.m_ValPrefix}{bucket_value}{self.m_DataBktSufix}"

    def _handler8(self, _, bucket_value):
        return f"{self.m_MmsBktName}{self.seperator}{self.m_ValPrefix}{self.m_AmtBktPrefix}{bucket_value}"

    def _handler9(self, _, bucket_value):
        return f"{self.m_MmsBktName}{self.seperator}{self.m_ValPrefix}{bucket_value}{self.m_MmsBktSufix}"

    def _handler10(self, _, bucket_value):
        return f"{self.m_GlobalBktName}{self.seperator}{self.m_ValPrefix}{self.m_AmtBktPrefix}{bucket_value}"
    
    def _default_handler(self, _, bucket_value):
        logger.critical("Invalid bucket type or category")
        return f"UNKNOWN{self.seperator}{self.m_ValPrefix}{bucket_value}"
