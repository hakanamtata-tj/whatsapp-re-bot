import httpx
import logging
from config import WHATSAPP_TOKEN, WHATSAPP_BASE_URL

logger = logging.getLogger("whatsapp")

async def send_whatsapp_message(to: str, text: str) -> bool:
    if not WHATSAPP_TOKEN or WHATSAPP_TOKEN == "your_token_here":
        logger.info(f"[MOCK] Would send to {to}: {text}")
        return True

    headers = {
        "Authorization": f"Bearer {WHATSAPP_TOKEN}",
        "Content-Type": "application/json",
    }
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": text},
    }
    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(WHATSAPP_BASE_URL, headers=headers, json=payload)
            if resp.status_code == 200:
                logger.info(f"Message sent to {to}")
                return True
            else:
                logger.error(f"Failed to send to {to}: {resp.status_code} {resp.text}")
                return False
    except httpx.TimeoutException:
        logger.error(f"Timeout sending to {to}")
        return False
    except Exception as e:
        logger.error(f"Error sending to {to}: {e}")
        return False

def validate_webhook(mode: str, token: str, expected: str) -> bool:
    return mode == "subscribe" and token == expected
