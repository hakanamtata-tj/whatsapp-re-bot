from apscheduler.schedulers.asyncio import AsyncIOScheduler
from datetime import datetime, timedelta
import asyncio
import logging

from config import BUILDER_CITY
from lead_manager import get_leads_for_followup, get_or_create_lead
from whatsapp_sender import send_whatsapp_message

logger = logging.getLogger("scheduler")

FOLLOWUP_MESSAGES = {
    2: "Hi {name}! Just checking in — still looking for a property in {city}? Happy to share some options that match your requirement.",
    5: "Hi {name}, hope you're doing well! We have some new listings. What's your availability this weekend for a quick site visit?",
    10: "Hi {name}! Last check-in from us — there's a limited offer this month on select properties. Let me know if you'd like details. No pressure at all.",
}

scheduler = AsyncIOScheduler()

async def send_followups():
    now = datetime.utcnow()
    for days, template in FOLLOWUP_MESSAGES.items():
        leads = get_leads_for_followup(days)
        for lead in leads:
            message = template.format(
                name=lead.get("name", "there"),
                city=BUILDER_CITY,
            )
            await send_whatsapp_message(lead["phone"], message)
            await asyncio.sleep(2)
            logger.info(f"Follow-up Day {days} sent to {lead['phone']}")

@scheduler.scheduled_job("cron", hour=10, minute=0)
async def daily_followup():
    logger.info("Running daily follow-up check")
    await send_followups()

def start_scheduler():
    scheduler.start()
    logger.info("Follow-up scheduler started (daily at 10 AM)")
    return scheduler
