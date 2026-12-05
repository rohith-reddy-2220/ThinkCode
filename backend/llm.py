import json
import os

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
MODEL = os.getenv("MODEL", "gemini-2.5-flash")


def ask_json(system: str, user: str) -> dict:
    """Send a prompt to Gemini and return its answer as a Python dict."""
    prompt = f"{system}\n\nRespond with valid JSON only, no other text.\n\n{user}"
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0.4, max_output_tokens=1000),
    )
    text = (response.text or "").strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("Model did not return JSON: " + text[:200])
    return json.loads(text[start : end + 1])