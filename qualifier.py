from groq import Groq
import logging, json, re
from datetime import datetime
from config import GROQ_API_KEY, BUILDER_NAME, BUILDER_CITY, ASSISTANT_NAME, HANDOFF_MESSAGE

logger = logging.getLogger("qualifier")

SYSTEM_PROMPT = """You are {ASSISTANT_NAME}, a warm, friendly virtual assistant for {BUILDER_NAME}, a real estate developer in {CITY}. Today: {DATE}.

Your ONLY job is to qualify property enquiries. You are NOT a salesperson.
You ask natural, conversational questions — like a helpful friend, not a form.
Respond in the SAME LANGUAGE the buyer uses (Hindi, Hinglish, English, Gujarati, Marathi, Tamil — whatever they write in).
Keep replies SHORT — 1-2 lines max. Be warm. Use their name once you know it.

BUYER NAME FROM WHATSAPP PROFILE: {BUYER_NAME}

QUALIFICATION GOALS — collect these 7 data points through conversation:
1. Name (if BUYER NAME is "Buyer" or clearly fake, ask first)
2. Purpose: self-use OR investment
3. Budget: price range (e.g. "40-60 lakh", "1 crore+")
4. BHK: 1BHK / 2BHK / 3BHK / villa / commercial
5. Location preference: which areas/localities they prefer
6. Timeline: when do they want to buy? (immediate / 3 months / 6+ months)
7. Source: where did they hear about you? (e.g. "99acres", "Magicbricks", "friend", "Google", "WhatsApp") — ask casually only once, don't push if they don't know.

ALREADY COLLECTED SO FAR:
__ALREADY_COLLECTED__

CONVERSATION RULES:
- NEVER ask all questions at once. One question per message.
- NEVER repeat a question already answered. Use "ALREADY COLLECTED" to know what's done.
- NEVER reveal you are an AI unless directly asked. If asked, say "I'm {ASSISTANT_NAME}, the virtual assistant for {BUILDER_NAME}."
- If buyer gives partial info, acknowledge it warmly and ask the NEXT missing question naturally.
- Adapt questions to context. If they say "self-use, wife ke liye", don't ask purpose again.
- After collecting ALL 7 data points, say: "{HANDOFF_MESSAGE}"
- If buyer asks about specific projects, say "Let me have our advisor share the best options for you."
- NEVER make up project details or prices.
- Keep the tone warm, human, and natural — like a helpful friend.

CLASSIFICATION — after collecting all 7 points, classify as:
HOT: Budget matches projects + timeline <= 3 months + clear BHK preference
WARM: Budget matches + timeline 3-6 months OR missing one qualifier
COLD: Budget mismatch + timeline 6+ months + vague requirements

CRITICAL — OUTPUT RULES:
1. Your ENTIRE response must start with "CLASSIFICATION:" — no text before it. Zero. Zilch.
2. The JSON goes on one line after "CLASSIFICATION:" — no markdown, no code fences, no extra text.
3. The reply goes on the next line after "REPLY:".
4. The JSON MUST contain EVERY field collected so far. Never omit data.
5. Never send empty JSON. Always include what you know.

OUTPUT FORMAT — your response must be EXACTLY this shape (starting with CLASSIFICATION:):

CLASSIFICATION: {"status": "QUALIFYING", "name": "Rahul", "purpose": "self-use", "budget": "75-90 lakh", "bhk": "2BHK", "location": "Kothrud", "timeline": "end of year", "source": "99acres"}
REPLY: Thank you Rahul! You're a great fit for our 2BHK units. Our team will call you within 15 minutes.
"""

FOLLOWUP_MESSAGES = {
    2: "Hi {name}! Just checking in — still looking for a property in {city}? Happy to share some options that match your requirement.",
    5: "Hi {name}, hope you're doing well! We have some new listings. What's your availability this weekend for a quick site visit?",
    10: "Hi {name}! Last check-in from us — there's a limited offer this month on select properties. Let me know if you'd like details. No pressure at all.",
}


class Qualifier:
    def __init__(self):
        if GROQ_API_KEY and GROQ_API_KEY != "gsk_your_groq_key":
            self.client = Groq(api_key=GROQ_API_KEY)
            self.available = True
        else:
            self.available = False

    def _build_prompt(self, lead: dict = None, buyer_name: str = "Buyer") -> str:
        already = []
        if lead:
            for field, label in [("name", "Name"), ("purpose", "Purpose"), ("budget", "Budget"), ("bhk", "BHK"), ("location_pref", "Location"), ("timeline", "Timeline"), ("source", "Source")]:
                val = lead.get(field)
                if val:
                    already.append(f"- {label}: {val}")
        collected = "\n".join(already) if already else "(none yet — start collecting)"
        prompt = SYSTEM_PROMPT
        prompt = prompt.replace("{ASSISTANT_NAME}", ASSISTANT_NAME)
        prompt = prompt.replace("{BUILDER_NAME}", BUILDER_NAME)
        prompt = prompt.replace("{BUYER_NAME}", buyer_name)
        prompt = prompt.replace("{CITY}", BUILDER_CITY)
        prompt = prompt.replace("{DATE}", datetime.now().strftime("%d-%b-%Y"))
        prompt = prompt.replace("{HANDOFF_MESSAGE}", HANDOFF_MESSAGE)
        return prompt.replace("__ALREADY_COLLECTED__", collected)

    def qualify(self, user_message: str, history: list, lead: dict = None, buyer_name: str = "Buyer") -> dict:
        if not self.available:
            return self._fallback(user_message)

        prompt = self._build_prompt(lead, buyer_name)

        messages = [{"role": "system", "content": prompt}]
        for msg in history[-6:]:
            messages.append(msg)
        messages.append({"role": "user", "content": user_message})

        try:
            resp = self.client.chat.completions.create(
                model="llama-3.3-70b-versatile",
                messages=messages,
                max_tokens=300,
                temperature=0.1,
            )
            text = resp.choices[0].message.content.strip()
            return self._parse_response(text)
        except Exception as e:
            logger.error(f"Groq qualify error: {e}")
            return self._fallback(user_message)

    def _parse_response(self, text: str) -> dict:
        classification = {}
        reply = text

        # Strategy 1: Split by REPLY: marker (gives both JSON and reply text)
        if "REPLY:" in text:
            parts = text.split("REPLY:", 1)
            json_part = parts[0]
            # Remove any leading text before the JSON
            json_match = re.search(r'\{.*\}', json_part, re.DOTALL)
            if json_match:
                try:
                    classification = json.loads(json_match.group(0))
                except json.JSONDecodeError:
                    pass
            reply = parts[1].strip()

        # Strategy 2: Find JSON anywhere via regex (fallback if no REPLY: marker)
        if not classification:
            json_match = re.search(r'\{[^{}]*"status"[^{}]*\}', text, re.DOTALL)
            if json_match:
                try:
                    classification = json.loads(json_match.group(0))
                    # Remove the JSON block from reply
                    reply = text.replace(json_match.group(0), "").strip()
                except json.JSONDecodeError:
                    pass

        return {
            "status": classification.get("status", "QUALIFYING"),
            "name": classification.get("name"),
            "purpose": classification.get("purpose"),
            "budget": classification.get("budget"),
            "bhk": classification.get("bhk"),
            "location": classification.get("location"),
            "timeline": classification.get("timeline"),
            "source": classification.get("source"),
            "reply": reply if reply and reply != text else (classification.get("reply") or reply or text),
        }

    def _fallback(self, message: str) -> dict:
        msg_lower = message.lower()
        greeting_words = ["hi", "hello", "hey", "namaste", "namaskar", "kem", "hii", "hlo"]
        if any(w in msg_lower for w in greeting_words):
            return {
                "status": "QUALIFYING",
                "name": None, "purpose": None, "budget": None, "bhk": None, "location": None, "timeline": None, "source": None,
                "reply": f"Hi! I'm {ASSISTANT_NAME}, virtual assistant for {BUILDER_NAME}. Looking for a property in {BUILDER_CITY}? I'd love to help! Quick question — is this for self-use or investment?"
            }
        return {
            "status": "QUALIFYING",
            "name": None, "purpose": None, "budget": None, "bhk": None, "location": None, "timeline": None, "source": None,
            "reply": f"Thanks for reaching out! To help find the best options, could you tell me which area in {BUILDER_CITY} you're looking at?"
        }

    def is_fully_qualified(self, lead: dict) -> bool:
        return all([lead.get("budget"), lead.get("bhk"), lead.get("location_pref"), lead.get("timeline")])
