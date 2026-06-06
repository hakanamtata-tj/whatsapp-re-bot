import os
from dotenv import load_dotenv

load_dotenv()

WHATSAPP_TOKEN = os.getenv("WHATSAPP_TOKEN", "")
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "myverify123")
WHATSAPP_API_VERSION = "v22.0"
WHATSAPP_BASE_URL = f"https://graph.facebook.com/{WHATSAPP_API_VERSION}/{WHATSAPP_PHONE_NUMBER_ID}/messages"

GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")

BUILDER_NAME = os.getenv("BUILDER_NAME", "My Builders")
BUILDER_CITY = os.getenv("BUILDER_CITY", "Pune")

LEADS_DB = "data/leads.db"
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
API_VIEW_KEY = os.getenv("API_VIEW_KEY", "changeme")
BROKER_PHONE_NUMBER = os.getenv("BROKER_PHONE_NUMBER", "")
ASSISTANT_NAME = os.getenv("ASSISTANT_NAME", "Priya")
HANDOFF_MESSAGE = "Our team will contact you shortly."
