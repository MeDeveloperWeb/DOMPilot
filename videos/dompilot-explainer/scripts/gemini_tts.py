"""Generate voiceover takes with Gemini TTS (Google AI Studio key in GEMINI_API_KEY).

  python scripts/gemini_tts.py --test "line" --voices Charon,Fenrir,Puck     → audio/vo/test_<voice>.wav
  python scripts/gemini_tts.py --voice Charon                                  → one take per line in LINES → audio/vo/<id>.wav

Output is 24 kHz 16-bit mono PCM written as WAV; vo.py resamples to 48 kHz when placing.
"""
import argparse, os, sys, wave
from google import genai
from google.genai import types

STYLE = ("Read this as a warm, confident narrator for a short, fast-paced tech explainer video. "
         "Brisk pace, natural intonation, clear diction, no theatrical emphasis, only very short pauses at punctuation. Text: ")

LINES = {
    "n1": "AI agents can already book your flights and fill your forms.",
    "n2": "But each click means a screenshot, a vision model, and a text reply to parse.",
    "n3": "DOMPilot skips all of that.",
    "n4": "Instead of a picture, it reads the page as a numbered list of buttons, links and inputs.",
    "n5": "One small encoder scores each element and picks the action and the text to type, in a single pass.",
    "n6": "A large language model still plans the task. DOMPilot executes each step and reads the page again.",
    "n7": "It learns from Mind2Web, runs on a laptop CPU, and the extractor already works on real sites.",
    "n8": "DOMPilot. A minor project at the University of Lucknow, by Prakash Chaurasia.",
}


def tts(client, model, voice, text, tries=4):
    import time
    for k in range(tries):
        try:
            return _tts(client, model, voice, text)
        except Exception as e:
            if '429' not in str(e) or k == tries - 1: raise
            print('rate limited, waiting 62 s'); time.sleep(62)


def _tts(client, model, voice, text):
    r = client.models.generate_content(
        model=model,
        contents=STYLE + text,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice))),
        ),
    )
    part = r.candidates[0].content.parts[0]
    return part.inline_data.data, part.inline_data.mime_type


def save_wav(path, pcm, rate=24000):
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="gemini-2.5-flash-preview-tts")
    ap.add_argument("--voice", default="Charon")
    ap.add_argument("--voices", default=None, help="comma list for --test")
    ap.add_argument("--test", default=None, help="one line to render on several voices")
    ap.add_argument("--only", default=None, help="comma list of line ids")
    ap.add_argument("--nostyle", action="store_true", help="send the bare text (newer TTS models read the style prompt aloud)")
    a = ap.parse_args()
    global STYLE
    if a.nostyle: STYLE = ""
    if os.path.exists(".env"):
        for ln in open(".env", encoding="utf8"):
            if "=" in ln and not ln.lstrip().startswith("#"):
                k, v = ln.strip().split("=", 1); os.environ.setdefault(k.strip(), v.strip().strip('"'))
    key = os.environ.get("GEMINI_API_KEY")
    if not key: sys.exit("GEMINI_API_KEY not set")
    client = genai.Client(api_key=key)
    os.makedirs("audio/vo", exist_ok=True)
    if a.test:
        for v in (a.voices or a.voice).split(","):
            pcm, mime = tts(client, a.model, v.strip(), a.test)
            p = f"audio/vo/test_{v.strip()}.wav"; save_wav(p, pcm); print(p, mime, f"{len(pcm) / 48000:.2f}s")
        return
    ids = a.only.split(",") if a.only else list(LINES)
    for i in ids:
        pcm, mime = tts(client, a.model, a.voice, LINES[i])
        p = f"audio/vo/{i}.wav"; save_wav(p, pcm); print(p, f"{len(pcm) / 48000:.2f}s")


if __name__ == "__main__":
    main()
