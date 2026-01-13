import os
import sys
import asyncio
import socket
from xml.etree.ElementTree import iterparse
import io
import configparser
from logger import logger
import httpx
from datetime import datetime

# Load config globally (only once)
config = configparser.ConfigParser()
base_path = os.path.dirname(sys.executable if getattr(sys, 'frozen', False) else __file__)
cfg_path = os.path.join(base_path, 'vasgw.cfg')
config.read(cfg_path)


# Initialize the API client globally
api_client = None

async def init_api_client():
    global api_client
    if api_client is None:
        api_client = httpx.AsyncClient(timeout=10)
        logger.info("API client initialized.")
    return api_client


async def close_api_client():
    global api_client
    if api_client:
        await api_client.aclose()
        api_client = None
        logger.info("API client closed.")


async def call_external_api(request_id, url, request):
    try:
        client = await init_api_client()

        logger.info(f"[{request_id}] URL: {url}, Request: {request}")
        response = await client.post(url, json=request)
        response.raise_for_status()

        return response.json(), 'success', response.status_code

    except httpx.ConnectError as e:
        logger.error(f"[{request_id}] API is DOWN or UNREACHABLE: {e}")
        return {"Response": "API is UNREACHABLE"}, '', 503
    
    except httpx.ReadTimeout as e:
        logger.error(f"[{request_id}] API timed out while waiting for a response: {e}")
        return {"Response": "Read timeout occurred"}, '', 504
    
    except httpx.HTTPStatusError as e:
        status_code = e.response.status_code
        logger.error(f"[{request_id}] API returned HTTP error {status_code}")
        return {"Response": "HTTP error occurred"}, '', status_code
    
    except httpx.RequestError as e:
        logger.error(f"[{request_id}] General API request error (network issue): {str(e)}")
        return {"Response": "Request error occurred"}, '', 500
    
    except Exception as e:
        logger.exception(f"[{request_id}] Unexpected error in API call: {e}")
        return {"Response": "Unexpected error occurred"}, '', 500
    

async def connect_to_xml_engine(host, port, request_xml, request_id):
    """Establish async connection to XML engine and return response."""
    try:
        reader, writer = await asyncio.open_connection(host, port)
        writer.write(request_xml.encode())
        await writer.drain()
        # logger.info(f"[{request_id}] Request sent to XML Engine")

        response = await asyncio.wait_for(reader.read(4096), timeout=10.0)
        # logger.info(f"[{request_id}] Received response from XML Engine")
        writer.close()
        await writer.wait_closed()

        return response.decode("utf-8")
    except (socket.error, asyncio.TimeoutError):
        return None


def parse_xml_resp(xml_data):
    """Parse Success/Failure XML into a dictionary."""
    parsed_data = {}
    xml_file = io.StringIO(xml_data)

    for event, elem in iterparse(xml_file, events=("end",)):
        if elem.tag == "Detail":
            name = elem.findtext("Name")
            value = elem.findtext("Value")
            if name:
                parsed_data[name] = value
        elif elem.tag == "ErrorCode":
            parsed_data["ErrorCode"] = elem.text
        elif elem.tag == "ErrorMessage":
            parsed_data["ErrorMessage"] = elem.text

    return parsed_data


def frame_ussd_response(message, fields):
    """Format and return a USSD XML response."""
    return (
        f'<USSDResponse><MSISDN>{fields.get("MSISDN", "")}</MSISDN>'
        f'<VoucherPin>{fields.get("VoucherPin", "")}</VoucherPin>'
        f'<DialogueId>{fields.get("DialogueId", "")}</DialogueId>'
        f'<ProviderId>{fields.get("ProviderId", "")}</ProviderId>'
        f'<ServiceCode>{fields.get("ServiceCode", "")}</ServiceCode>'
        f'<TerminateFlag>Y</TerminateFlag>'
        f'<Response>{message}</Response></USSDResponse>'
    )


def validate_msisdn(fields, msisdn_prefix, msisdn_max_length, request_id):
        msisdn = fields.get("MSISDN", "").strip()
        logger.info(f"[{request_id}] Input msisdn: {msisdn}")

        if not msisdn.isdigit():
            return False

        # Trim prefix if present
        if msisdn_prefix and msisdn.startswith(msisdn_prefix):
            msisdn = msisdn[len(msisdn_prefix):]
            logger.info(f"[{request_id}] After prefix trim: {msisdn}")

        # Ensure max length
        fields["MSISDN"] = msisdn[-msisdn_max_length:]
        logger.info(f"[{request_id}] After max length: {fields['MSISDN']}")
        return True


def format_datetime(date_str):
    if not date_str or date_str.strip().upper() == "NULL":
        return ""
        
    date_str = date_str.strip()
    formats = (
        "%d-%b-%Y %H:%M:%S",   # e.g. 05-Jul-2021 12:30:00
        "%d-%b-%Y",            # e.g. 03-May-2030
        "%Y/%m/%d %H:%M:%S",   # e.g. 2021/07/05 12:30:00
        "%Y-%m-%dT%H:%M:%SZ",  # e.g. 2021-07-05T00:00:00Z
    )
    
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue

    return date_str

def format_date(date_str):
    if not date_str or date_str.strip().upper() == "NULL":
        return ""
        
    date_str = date_str.strip()
    formats = (
        "%d-%b-%Y %H:%M:%S",   # e.g. 05-Jul-2021 12:30:00
        "%d-%b-%Y",            # e.g. 03-May-2030
        "%Y/%m/%d %H:%M:%S",   # e.g. 2021/07/05 12:30:00
        "%Y-%m-%dT%H:%M:%SZ",  # e.g. 2021-07-05T00:00:00Z
    )
    
    for fmt in formats:
        try:
            return datetime.strptime(date_str, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue

    return date_str