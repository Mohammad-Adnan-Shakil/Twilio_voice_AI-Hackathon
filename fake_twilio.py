"""Pretends to be Twilio Conversation Relay, so the server can be tested with no credits.

Start the server first (python server.py), then in a second terminal:

  python fake_twilio.py                  a scripted call with two interruptions
  python fake_twilio.py --talk           type as the patient
  python fake_twilio.py --talk --lang hi

In --talk mode, start a line with ! to cut the agent off after 4 words. Ctrl+C hangs up.
"""
import argparse
import asyncio
import json
import sys
import time

import websockets

from phone import public_host, sign

# (patient line, words of the agent's reply heard before the patient cuts in; None = all of it)
SCRIPT = [
    ("yes speaking", None),
    ("1964", None),
    ("wait wait, who is this?", 6),
    ("will it cost a lot of money", None),
    ("okay find me a time", None),
    ("the first one is fine", 9),
    ("yes book it", None),
]


async def main():
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="ws://127.0.0.1:8080/ws")
    ap.add_argument("--patient", default="ramesh")
    ap.add_argument("--lang", default="en", choices=["en", "hi"])
    ap.add_argument("--talk", action="store_true")
    args = ap.parse_args()
    script = iter(SCRIPT)

    host = public_host(args.url.split("/")[2])
    headers = {"X-Twilio-Signature": sign(f"wss://{host}/ws", {})}    # like the real one
    async with websockets.connect(args.url, additional_headers=headers) as ws:
        async def send(**m):
            await ws.send(json.dumps(m))

        async def speaking(who, value):
            await send(type="info", name=who, value=value)

        await send(type="setup", sessionId="VXfake", callSid=f"CAfake{int(time.time())}",
                   direction="outbound-api", customParameters={"patient": args.patient, "lang": args.lang})
        stopped = None
        while True:
            m = json.loads(await ws.recv())
            if m["type"] == "language":
                print(f"       [voice switched to {m['ttsLanguage']}]")
                continue
            if m["type"] == "end":
                print(f"       [server ended the call] {m.get('handoffData')}")
                return
            if stopped:
                print(f"       [reply after {round((time.monotonic() - stopped) * 1000)} ms]")
            await speaking("agentSpeaking", "on")
            if not m["interruptible"]:
                print(f"AGENT: {m['token']}\n")
                await speaking("agentSpeaking", "off")
                continue

            if args.talk:
                print(f"AGENT: {m['token']}\n")
                await speaking("clientSpeaking", "on")      # typing counts as talking
                said = (await asyncio.to_thread(input, "YOU:   ")).strip()
                cut = 4 if said.startswith("!") else None
                said = said.lstrip("!").strip() or "..."
            else:
                said, cut = next(script, (None, None))
                if said is None:
                    print(f"AGENT: {m['token']}\n\n[script finished but the call did not end]")
                    return
            heard = " ".join(m["token"].split()[:cut]) if cut else m["token"]
            if not args.talk:
                print(f"AGENT: {heard}" + (" --[patient cuts in]" if cut else "") + "\n")
                print(f"YOU:   {said}")
            if cut:
                await send(type="interrupt", utteranceUntilInterrupt=heard, durationUntilInterruptMs=400 * cut)
            await speaking("agentSpeaking", "off")
            await speaking("clientSpeaking", "on")
            await speaking("clientSpeaking", "off")
            stopped = time.monotonic()
            await send(type="prompt", voicePrompt=said, lang=f"{args.lang}-IN", last=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, EOFError):
        print("\n[you hung up]")
    except OSError:
        print("Cannot reach the server. Start it first in another terminal: python server.py")
    except websockets.InvalidStatus:
        print("The server refused the call. Restart it so both terminals use the same .env")
    except websockets.ConnectionClosed:
        print("[server closed the connection] Look at the server terminal for the reason.")
