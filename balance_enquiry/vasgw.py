# import asyncio
# import uuid
# from xml.etree.ElementTree import fromstring, ParseError
# from logger import logger
# from Registration import RegistrationManager
# from Balance_enquiry import BalanceEnquiry
# from Voucher_recharge import RunRecharge
# from Bucket_details import Bucketdetails
# from Etopup import Etopup
# from common_utils import frame_ussd_response, init_api_client, close_api_client, config


# class EchoServer:
#     def __init__(self):
#         self.host = config.get('server', 'vasgw_host')
#         self.port = config.get('server', 'vasgw_port')
#         self.invalid_request = config.get('parse_request', 'invalid_request')

#         self.registry = RegistrationManager()
#         self.balance_enquiry = BalanceEnquiry()
#         self.run_recharge = RunRecharge()
#         self.bucket_details = Bucketdetails()
#         self.etopup = Etopup()

#         self.shortcode_handlers = self._load_shortcode_handlers()

#     def _load_shortcode_handlers(self):
#         sc = config['shortcodes'] if config.has_section('shortcodes') else {}
#         handlers = {
#             (sc.get('balance_enquiry') or '133'): self.balance_enquiry.check_balance_enquiry,
#             (sc.get('voucher_recharge') or '122'): self.run_recharge.run_recharge,
#             (sc.get('bucket_details') or '134'): self.bucket_details.bucket_details,
#             (sc.get('etopup') or '113'): self.etopup.etopup,
#         }
#         return handlers

#     async def handle_client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
#         addr = writer.get_extra_info('peername')
#         logger.info(f"[CLIENT {addr}] Connected")

#         inst_id = None
#         try:
#             # ----- Handling Reg Request -----
#             data = await reader.readuntil(b'</USSD_REG_REQ>')

#             if not data:
#                 logger.info(f"[CLIENT {addr}] Disconnected.")
#                 return

#             request_id = "Reg"
#             message = data.decode("utf-8")
#             logger.info(f"[{request_id}] Received Registration request from {addr}: {message}")

#             try:
#                 parsed_msg = fromstring(message)
#             except ParseError as e:
#                 logger.error(f"[{request_id}] Invalid XML in registration: {e}")
#                 await self.safe_send(writer, frame_ussd_response(self.invalid_request, {}), request_id)
#                 return

#             if parsed_msg.tag != "USSD_REG_REQ":
#                 logger.warning(f"[{request_id}] First message must be USSD_REG_REQ. Got: {parsed_msg.tag}")
#                 await self.safe_send(writer, frame_ussd_response(self.invalid_request, {}), request_id)
#                 return

#             inst_id = parsed_msg.findtext("INST_ID")
#             response = await self.registry.register_instance(inst_id, writer, request_id)

#             await self.safe_send(writer, response, request_id)
#             logger.info(f"[{request_id}] Registration request completed")

#             # ----- Handling USSD Requests -----
#             while True:
#                 data = await reader.readuntil(b'</USSDRequest>')
#                 if not data:
#                     logger.info(f"[CLIENT {addr}] Disconnected.")
#                     break

#                 request_id = f"REQ-{uuid.uuid4().hex[:8]}"
#                 message = data.decode("utf-8")
#                 logger.info(f"[{request_id}] Received from {addr}: {message}")

#                 try:
#                     parsed_msg = fromstring(message)
#                 except ParseError as e:
#                     logger.error(f"[{request_id}] Invalid XML: {e}")
#                     await self.safe_send(writer, frame_ussd_response(self.invalid_request, {}), request_id)
#                     logger.info(f"[{request_id}] ===== End of USSD Request =====")
#                     continue

#                 if parsed_msg.tag != "USSDRequest":
#                     logger.warning(f"[{request_id}] Invalid tag. Must be USSDRequest. Got: {parsed_msg.tag}")
#                     await self.safe_send(writer, frame_ussd_response(self.invalid_request, {}), request_id)
#                     logger.info(f"[{request_id}] ===== End of USSD Request =====")
#                     continue

#                 response = await self._handle_ussd_request(parsed_msg, request_id)
#                 await self.safe_send(writer, response, request_id)
#                 logger.info(f"[{request_id}] ===== End of USSD Request =====")

#         except asyncio.TimeoutError:
#             logger.warning(f"[CLIENT {addr}] Unresponsive, disconnecting.")
#         except asyncio.CancelledError:
#             logger.warning(f"[CLIENT {addr}] Connection cancelled")
#         except Exception as e:
#             logger.error(f"[CLIENT {addr}] Unexpected error: {e}")
#         finally:
#             if inst_id:
#                 await self.registry.remove_instance(inst_id)
#             writer.close()
#             await writer.wait_closed()
#             logger.info(f"[CLIENT {addr}] Connection closed")

#     async def _handle_ussd_request(self, parsed_msg, request_id):
#         fields = {elem.tag: (elem.text or "").strip() for elem in parsed_msg}

#         shortcode = fields.get("ServiceCode")
#         handler = self.shortcode_handlers.get(shortcode)

#         if not handler:
#             logger.warning(f"[{request_id}] Unknown shortcode: {shortcode}")
#             return frame_ussd_response(self.invalid_request, {})

#         response = await handler(fields, request_id)
#         # logger.info(f"[{request_id}] {shortcode} response: {response}")
#         return response

#     async def safe_send(self, writer, final_response: str, request_id: str):
#         logger.info(f"[{request_id}] Final response: {final_response}")
#         try:
#             writer.write(final_response.encode())
#             await writer.drain()
#         except (BrokenPipeError, ConnectionResetError):
#             logger.warning(f"[{request_id}] Client connection broken, unable to send data.")

#     async def start_server(self):
#         await init_api_client()
#         logger.info("HTTP client initialized during server startup")
#         print("HTTP client initialized during server startup")

#         logger.info(f"Starting TCP server on {self.host} {self.port}")
#         print(f"Starting TCP server on {self.host} {self.port}")
#         self.server = await asyncio.start_server(self.handle_client, self.host, self.port)
#         async with self.server:
#             await self.server.serve_forever()

#     async def shutdown(self):
#         await close_api_client()
#         logger.info("HTTP client closed")
#         print("HTTP client closed")

#         if self.server:
#             self.server.close()
#             await self.server.wait_closed()
#             logger.info("TCP server socket closed.")
#             print("TCP server socket closed.")


# if __name__ == "__main__":
#     server = EchoServer()

#     async def main():
#         try:
#             await server.start_server()
#         except KeyboardInterrupt:
#             logger.info("Server shutting down due to KeyboardInterrupt...")
#             print("Server shutting down due to KeyboardInterrupt...")
#             await server.shutdown()
#         except asyncio.CancelledError:
#             logger.warning("Main task was cancelled.")
#             print("Main task was cancelled.")
#             await server.shutdown()
#         except Exception as e:
#             logger.exception(f"Server shutting down due to unexpected exception: {e}")
#             print(f"Server shutting down due to unexpected exception: {e}")
#             await server.shutdown()
#         finally:
#             logger.info("VasGW Server process terminated.")
#             print("VasGW Server process terminated.")

#     try:
#         asyncio.run(main())
#     except Exception as e:
#         logger.exception(f"Fatal error in main event loop: {e}")
#         print(f"Fatal error in main event loop: {e}")

x="hello, python!"
print(x[7:13])