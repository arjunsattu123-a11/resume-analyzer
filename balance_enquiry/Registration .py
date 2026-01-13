import asyncio
from logger import logger


class RegistrationManager:
    def __init__(self):
        self._instances = {}
        self._lock = asyncio.Lock()

    async def register_instance(self, inst_id: str, writer, request_id) -> str:
        if inst_id is None:
            logger.info("[{request_id}] Invalid registration request: missing INST_ID")
            return "<USSD_REG_RESP><REG_STATUS>0</REG_STATUS><REG_RESP_CODE>-1</REG_RESP_CODE></USSD_REG_RESP>"

        async with self._lock:
            if inst_id in self._instances:
                logger.info(f"[{request_id}] INST_ID {inst_id} already registered")
                return "<USSD_REG_RESP><REG_STATUS>0</REG_STATUS><REG_RESP_CODE>-1</REG_RESP_CODE></USSD_REG_RESP>"
            else:
                self._instances[inst_id] = writer
                logger.info(f"[{request_id}] INST_ID {inst_id} registered successfully")
                return "<USSD_REG_RESP><REG_STATUS>0</REG_STATUS><REG_RESP_CODE>0</REG_RESP_CODE></USSD_REG_RESP>"

    async def remove_instance(self, inst_id: str):
        async with self._lock:
            if inst_id in self._instances:
                del self._instances[inst_id]
                logger.info(f"INST_ID {inst_id} removed from registry")

    async def get_writer(self, inst_id: str):
        async with self._lock:
            return self._instances.get(inst_id)
