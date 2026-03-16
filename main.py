import requests
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from twilio.rest import Client
from google import genai
import os, time

app = FastAPI()


# ---------------- TWILIO ----------------
twilio_client = Client(
    os.environ["TWILIO_SID"],
    os.environ["TWILIO_AUTH_TOKEN"]
)

TWILIO_NUMBER = "whatsapp:+14155238886"

# ---------------- GEMINI ----------------
# IMPORTANT: force REST transport so SDK talks to new Gemini API
client = genai.Client(
    api_key=os.environ["GEMINI_API_KEY"])

# ---------------- RATE CONTROL ----------------
last_user_message = {}
last_user_call_time = {}
conversation_memory={}
MAX_HISTORY=10


def ask_gemini(user_number: str, user_msg: str):

    now = time.time()

    # ----- duplicate message protection -----
    if last_user_message.get(user_number) == user_msg:
        return None
    last_user_message[user_number] = user_msg

    # ----- rate limit -----
    if now - last_user_call_time.get(user_number, 0) < 6:
        return "Easy 😄 give me a few seconds..."
    last_user_call_time[user_number] = now


    # ===== MEMORY LOAD =====
    history = conversation_memory.get(user_number, [])

    # add new user message
    history.append({"role": "user", "text": user_msg})

    # keep only last N messages
    history = history[-MAX_HISTORY:]

    # build conversation text for Gemini
    conversation_text = ""
    for msg in history:
        if msg["role"] == "user":
            conversation_text += f"User: {msg['text']}\n"
        else:
            conversation_text += f"Assistant: {msg['text']}\n"

    try:
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"
        params = {"key": os.environ["GEMINI_API_KEY"]}

        data = {
            "contents": [
                {
                    "parts": [
                        {
                            "text":
                            "You are a helpful WhatsApp assistant. Reply naturally.\n\n"
                            + conversation_text +
                            "\nAssistant:"
                        }
                    ]
                }
            ]
        }

        r = requests.post(url, params=params, json=data)
        result = r.json()

        if "candidates" not in result:
            print("FULL GEMINI RESPONSE:", result)
            return "⚠️ AI couldn't answer right now"

        reply = result["candidates"][0]["content"]["parts"][0]["text"]

        # ===== SAVE BOT REPLY INTO MEMORY =====
        history.append({"role": "bot", "text": reply})
        conversation_memory[user_number] = history

        print("MEMORY:", conversation_memory[user_number])
        print("RAW GEMINI:", reply)

        return reply

    except Exception as e:
        print("GEMINI ERROR:", e)
        return "⚠️ AI temporarily busy"


# ---------------- WEBHOOK ----------------
print("===== LOADED FROM =====", __file__)

@app.post("/webhook")
async def whatsapp_webhook(request: Request):
    form = await request.form()

    user_msg = form.get("Body")
    user_number = form.get("From")

    print("User said:", user_msg, "from", user_number)

    reply = ask_gemini(user_number, user_msg)

    if reply is None:
        return PlainTextResponse("OK")

    print("BOT REPLY:", reply)

    try:
        twilio_client.messages.create(
            from_=TWILIO_NUMBER,
            to=user_number,
            body=reply
        )
        print("Reply sent to WhatsApp")

    except Exception as e:
        print("TWILIO SEND ERROR:", e)

    return PlainTextResponse("OK")