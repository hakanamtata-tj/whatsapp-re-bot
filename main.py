import logging, json
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import FastAPI, Request, BackgroundTasks
from fastapi.responses import PlainTextResponse, HTMLResponse

from config import (
    WHATSAPP_VERIFY_TOKEN, API_VIEW_KEY, BUILDER_NAME, BUILDER_CITY,
    BROKER_PHONE_NUMBER
)
from lead_manager import get_or_create_lead, update_lead, add_to_history, get_all_leads
from whatsapp_sender import send_whatsapp_message, validate_webhook
from qualifier import Qualifier, FOLLOWUP_MESSAGES
from scheduler import start_scheduler

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("main")

qualifier = Qualifier()


async def on_new_stock(new_items):
    pass


@asynccontextmanager
async def lifespan(app: FastAPI):
    sched = start_scheduler()
    logger.info(f"RE Bot started — {BUILDER_NAME}, {BUILDER_CITY}")
    yield
    sched.shutdown()


app = FastAPI(title="RE Lead Bot", lifespan=lifespan)


@app.get("/")
async def root():
    return {"status": "running", "builder": BUILDER_NAME, "city": BUILDER_CITY}


@app.get("/webhook/whatsapp")
async def verify_webhook(request: Request):
    params = request.query_params
    mode = params.get("hub.mode", "")
    token = params.get("hub.verify_token", "")
    challenge = params.get("hub.challenge", "")
    if validate_webhook(mode, token, WHATSAPP_VERIFY_TOKEN):
        return PlainTextResponse(challenge)
    return PlainTextResponse("Verification failed", status_code=403)


@app.post("/webhook/whatsapp")
async def handle_whatsapp(request: Request, bg: BackgroundTasks):
    try:
        data = await request.json()
        entry = data.get("entry", [{}])[0]
        changes = entry.get("changes", [{}])[0]
        value = changes.get("value", {})
        messages = value.get("messages", [])
        metadata = value.get("metadata", {})
        display_phone = metadata.get("displayPhoneNumber", "")

        if not messages:
            return {"status": "ok"}

        for msg in messages:
            if msg.get("type") == "text":
                from_number = msg.get("from", "")
                msg_text = msg["text"]["body"]
                name = msg.get("profile", {}).get("name", "Buyer")
                bg.add_task(process_lead, from_number, name, msg_text, display_phone)
        return {"status": "ok"}
    except Exception as e:
        logger.error(f"Webhook error: {e}")
        return {"status": "ok"}


async def process_lead(phone: str, name: str, message: str, broker_num: str):
    lead = get_or_create_lead(phone, name, broker_num)

    if lead.get("status") in ("HOT", "WARM", "COLD"):
        logger.info(f"Returning lead {phone} — resetting from {lead['status']} to QUALIFYING")
        update_lead(phone, {"status": "QUALIFYING"})
        lead["status"] = "QUALIFYING"
        add_to_history(phone, "system", "Buyer is returning with possibly changed requirements. Treat as fresh qualification.")

    add_to_history(phone, "user", message)

    history = json.loads(lead["history"]) if isinstance(lead.get("history"), str) else lead.get("history", [])
    if not isinstance(history, list):
        history = []
    history.append({"role": "user", "content": message})

    result = qualifier.qualify(message, history, lead, name)

    reply = result.get("reply", "Thanks for reaching out! Our team will contact you.")
    extracted_name = result.get("name") or name
    classifications = {
        "status": result.get("status", "QUALIFYING"),
        "name": extracted_name,
        "purpose": result.get("purpose"),
        "budget": result.get("budget"),
        "bhk": result.get("bhk"),
        "location": result.get("location", result.get("location_pref")),
        "timeline": result.get("timeline"),
        "source": result.get("source"),
    }

    updates = {"status": classifications["status"]}
    old_vals = {}
    fields_map = {
        "name": "name", "purpose": "purpose", "budget": "budget",
        "bhk": "bhk", "location": "location_pref", "timeline": "timeline", "source": "source"
    }
    for new_key, db_key in fields_map.items():
        new_val = classifications.get(new_key)
        if new_val:
            updates[db_key] = new_val
            old_val = lead.get(db_key)
            if old_val and old_val != new_val:
                old_vals[new_key] = old_val

    if old_vals:
        prev = json.loads(lead.get("previous_reqs", "[]"))
        prev.append({"changed_at": datetime.utcnow().isoformat(), "from": old_vals})
        updates["previous_reqs"] = json.dumps(prev)
        log_change = ", ".join(f"{k}: {v} → {classifications.get(k)}" for k, v in old_vals.items())
        logger.info(f"Lead {phone} changed requirements: {log_change}")

    update_lead(phone, updates)
    add_to_history(phone, "assistant", reply)

    await send_whatsapp_message(phone, reply)

    if classifications["status"] == "HOT":
        await send_hot_alert(phone, extracted_name, classifications)


async def send_hot_alert(phone: str, name: str, info: dict):
    broker_num = BROKER_PHONE_NUMBER
    if not broker_num:
        return
    source_line = f"Source: {info.get('source', '?')}" if info.get("source") else ""
    alert = (
        f"🔥 HOT LEAD — Call Immediately\n\n"
        f"Name: {name}\nPhone: {phone}\n"
        f"Purpose: {info.get('purpose', '?')}\n"
        f"Budget: {info.get('budget', '?')}\n"
        f"BHK: {info.get('bhk', '?')}\n"
        f"Location: {info.get('location', '?')}\n"
        f"Timeline: {info.get('timeline', '?')}\n"
        f"{source_line}\n\n"
        f"Call them NOW ↑"
    )
    await send_whatsapp_message(broker_num, alert)
    logger.info(f"HOT alert sent to broker {broker_num} for lead {name}")


@app.get("/leads")
async def view_leads(key: str = ""):
    if key != API_VIEW_KEY:
        return PlainTextResponse("Unauthorized", status_code=401)
    leads = get_all_leads()
    return {"leads": leads}


@app.post("/broadcast")
async def broadcast(request: Request, key: str = ""):
    if key != API_VIEW_KEY:
        return {"error": "Unauthorized"}
    try:
        body = await request.json()
        message = body.get("message", "").strip()
        status_filter = body.get("status_filter", "").strip()
        if not message:
            return {"error": "Message is required"}

        leads = get_all_leads()
        if status_filter:
            leads = [l for l in leads if l["status"] == status_filter]

        sent = 0
        failed = 0
        for l in leads:
            phone = l.get("phone", "")
            if not phone:
                continue
            try:
                ok = await send_whatsapp_message(phone, message)
                if ok:
                    sent += 1
                else:
                    failed += 1
            except Exception:
                failed += 1
        return {"message": f"Sent to {sent} leads" + (f", {failed} failed" if failed else "")}
    except Exception as e:
        return {"error": str(e)}


@app.get("/dashboard")
async def dashboard(key: str = ""):
    if key != API_VIEW_KEY:
        return PlainTextResponse("Unauthorized", status_code=401)
    leads = get_all_leads()
    hot = [l for l in leads if l["status"] == "HOT"]
    warm = [l for l in leads if l["status"] == "WARM"]
    cold = [l for l in leads if l["status"] == "COLD"]
    qualifying = [l for l in leads if l["status"] == "QUALIFYING"]

    title = f"Lead Dashboard — {BUILDER_NAME}"
    rows = ""
    for l in leads:
        color = {"HOT": "dc3545", "WARM": "ffc107", "COLD": "6c757d", "QUALIFYING": "0d6efd"}
        c = color.get(l["status"], "0d6efd")
        changes = []
        prev_list = json.loads(l.get("previous_reqs", "[]"))
        for ch in prev_list[-3:]:
            detail = ", ".join(f"{k}: {v}" for k, v in ch.get("from", {}).items())
            changes.append(detail)
        change_badge = f'<span style="color:#e67e22;font-size:11px;">↻ {" | ".join(changes)}</span>' if changes else ""
        rows += f"""
        <tr style="border-bottom:1px solid #eee;">
            <td style="padding:10px 12px;">{l.get('name','?')}</td>
            <td style="padding:10px 12px;color:#666;">{l.get('phone','')}</td>
            <td style="padding:10px 12px;"><span style="background:#{c};color:#fff;padding:3px 10px;border-radius:12px;font-size:12px;">{l['status']}</span></td>
            <td style="padding:10px 12px;font-size:12px;">{l.get('purpose') or '-'}</td>
            <td style="padding:10px 12px;">{l.get('budget') or '-'}</td>
            <td style="padding:10px 12px;">{l.get('bhk') or '-'}</td>
            <td style="padding:10px 12px;">{l.get('location_pref') or '-'}</td>
            <td style="padding:10px 12px;">{l.get('timeline') or '-'}</td>
            <td style="padding:10px 12px;font-size:11px;color:#888;">{l.get('source') or '-'}</td>
            <td style="padding:10px 12px;font-size:11px;">{change_badge}</td>
            <td style="padding:10px 12px;font-size:12px;color:#999;">{l.get('last_msg_at','')[:16]}</td>
        </tr>"""

    html = f"""<!DOCTYPE html>
<html><head><title>{title}</title>
<style>body{{font-family:-apple-system,sans-serif;background:#f8f9fa;margin:0;padding:30px;}}
h1{{font-size:24px;margin-bottom:10px;}}
.summary{{display:flex;gap:15px;margin:20px 0;}}
.card{{padding:15px 20px;border-radius:8px;color:#fff;min-width:120px;}}
.card h2{{margin:0;font-size:28px;}}
.card p{{margin:5px 0 0;font-size:13px;opacity:.9;}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden;box-shadow:0 1px 4px rgba(0,0,0,.08);}}
th{{text-align:left;padding:12px;background:#f1f3f5;font-size:12px;text-transform:uppercase;color:#666;}}
.broadcast{{background:#fff;border-radius:8px;padding:20px;margin:20px 0;box-shadow:0 1px 4px rgba(0,0,0,.08);}}
.broadcast h3{{margin:0 0 10px;}}
.broadcast textarea{{width:100%;padding:10px;border:1px solid #ddd;border-radius:6px;resize:vertical;font-size:14px;box-sizing:border-box;}}
.broadcast select,.broadcast button{{padding:8px 14px;border-radius:6px;font-size:14px;margin-top:8px;}}
.broadcast button{{background:#0d6efb;color:#fff;border:none;cursor:pointer;}}
.broadcast button:hover{{background:#0b5ed7;}}
.broadcast .result{{margin-top:10px;padding:10px;border-radius:6px;display:none;}}
</style></head><body>
<h1>{title}</h1>
<div class="summary">
<div class="card" style="background:#0d6efb;"><h2>{len(qualifying)}</h2><p>Qualifying</p></div>
<div class="card" style="background:#dc3545;"><h2>{len(hot)}</h2><p>Hot</p></div>
<div class="card" style="background:#ffc107;color:#333;"><h2>{len(warm)}</h2><p>Warm</p></div>
<div class="card" style="background:#6c757d;"><h2>{len(cold)}</h2><p>Cold</p></div>
</div>

<div class="broadcast">
<h3>Broadcast Message</h3>
<form id="broadcastForm">
<textarea id="msg" rows="3" placeholder="Type your message here..." required></textarea><br>
<select id="statusFilter">
<option value="">All Leads</option>
<option value="QUALIFYING">Qualifying</option>
<option value="HOT">Hot</option>
<option value="WARM">Warm</option>
<option value="COLD">Cold</option>
</select>
<button type="submit">Send Broadcast</button>
</form>
<div class="result" id="result"></div>
</div>

<script>
document.getElementById('broadcastForm').onsubmit = async function(e) {{
    e.preventDefault();
    const btn = this.querySelector('button');
    btn.disabled = true; btn.textContent = 'Sending...';
    const res = await fetch('/broadcast?key={API_VIEW_KEY}', {{
        method: 'POST',
        headers: {{'Content-Type':'application/json'}},
        body: JSON.stringify({{
            message: document.getElementById('msg').value,
            status_filter: document.getElementById('statusFilter').value
        }})
    }});
    const data = await res.json();
    const el = document.getElementById('result');
    el.style.display = 'block';
    el.style.background = data.error ? '#f8d7da' : '#d4edda';
    el.style.color = data.error ? '#721c24' : '#155724';
    el.textContent = data.error || data.message;
    btn.disabled = false; btn.textContent = 'Send Broadcast';
}};
</script>

<table><thead><tr><th>Name</th><th>Phone</th><th>Status</th><th>Purpose</th><th>Budget</th><th>BHK</th><th>Location</th><th>Timeline</th><th>Source</th><th>Changes</th><th>Last Msg</th></tr></thead><tbody>{rows}</tbody></table>
</body></html>"""
    return HTMLResponse(html)
