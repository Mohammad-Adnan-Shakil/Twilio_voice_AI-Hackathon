"""The call server.

  python server.py          http://localhost:8080

/twiml tells Twilio how to run the call, /ws is the live call, /health is for uptime checks.
"""
import asyncio
import json
import os
from pathlib import Path
from xml.sax.saxutils import quoteattr

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response

import db
from data import PATIENTS
from nlu import MODEL, understand, warm_up
from phone import from_twilio, public_host, send_sms
from session import CALL_TYPES, LOCALE, Session

app = FastAPI(title="DRISHTI Call")
CALLS = Path("calls")


def save(record):
    CALLS.mkdir(exist_ok=True)
    name = "".join(c for c in record["call_sid"] if c.isalnum()) or "unknown"
    path = CALLS / f"{record['started_at'].replace(':', '')}-{name}.json"
    path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    try:
        where = "database" if db.save_call(record) else "file only, no DATABASE_URL"
    except Exception as e:
        where = f"file only, database failed: {type(e).__name__}: {e}"[:200]
    print(f"[call ended] {record['outcome']['status']}, {record['seconds']} s, saved {path} ({where})")


@app.get("/health")
def health():
    return {"ok": True, "model": MODEL}


@app.api_route("/twiml", methods=["GET", "POST"])
async def twiml(request: Request, patient: str = "ramesh", lang: str = "en", kind: str = ""):
    host = public_host(request.headers["host"])
    query = f"?{request.url.query}" if request.url.query else ""
    form = dict(await request.form()) if request.method == "POST" else {}
    if not from_twilio(f"https://{host}/twiml{query}", form, request.headers.get("x-twilio-signature")):
        raise HTTPException(403, "not signed by Twilio")
    kind = kind or PATIENTS.get(patient, {}).get("call_type")
    if patient not in PATIENTS or lang not in LOCALE or kind not in CALL_TYPES:
        raise HTTPException(400, "unknown patient, language or kind")
    languages = "".join(f"<Language code={quoteattr(code)}/>" for code in LOCALE.values())
    return Response(media_type="text/xml", content=(
        '<?xml version="1.0" encoding="UTF-8"?><Response><Connect>'
        f'<ConversationRelay url={quoteattr(f"wss://{host}/ws")} language="{LOCALE[lang]}" '
        'interruptible="speech" ignoreBackchannel="true" events="speaker-events">'
        f'{languages}<Parameter name="patient" value={quoteattr(patient)}/>'
        f'<Parameter name="lang" value={quoteattr(lang)}/>'
        f'<Parameter name="kind" value={quoteattr(kind)}/>'
        "</ConversationRelay></Connect></Response>"))


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    url = f"wss://{public_host(websocket.headers['host'])}/ws"
    if not from_twilio(url, {}, websocket.headers.get("x-twilio-signature")):
        print("[rejected] a connection not signed by Twilio")
        await websocket.close(1008)
        return
    await websocket.accept()
    warming = asyncio.create_task(asyncio.to_thread(warm_up))
    session = Session(websocket.send_json, understand, save, send_sms, db.reserve, db.full_slots)
    try:
        while True:
            await session.on_message(json.loads(await websocket.receive_text()))
    except WebSocketDisconnect:
        pass
    finally:
        await session.on_disconnect()
        await warming


if __name__ == "__main__":
    print(f"Model: {MODEL}")
    uvicorn.run(app, host="127.0.0.1", port=int(os.getenv("PORT", "8080")), log_level="warning")
