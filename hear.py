"""Listener service: Whisper speech recognition on 127.0.0.1:7231 (same API as the Japanese tutor's hear.py).

GET  /  -> {"ready", "model", "device", "error", "last_ms", "answers"}
POST /  {"wav": base64 16 kHz mono 16-bit wav, "lang": "en"|"ja", "both": bool}
        -> {"en": {"text", "words":[{"w","p","s","e"}], "no_speech"}, "ja": {...}, "ms"}
Needs faster-whisper (the Japanese tutor's .venv-hear has it). Model: ET_WHISPER (default large-v3-turbo),
device ET_DEVICE (default cuda). Exits when the English tutor server on :7230 has been gone for 2 minutes.
"""
import base64, io, json, os, sys, threading, time, wave, urllib.request
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

PORT = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 7231
STATE = {"ready": False, "model": os.environ.get("ET_WHISPER", "large-v3-turbo"),
         "device": os.environ.get("ET_DEVICE", "cuda"), "error": None, "last_ms": 0, "answers": 0}
MODEL = [None]
LOCK = threading.Lock()


def load():
    try:
        from faster_whisper import WhisperModel
        ct = "float16" if STATE["device"] == "cuda" else "int8"
        MODEL[0] = WhisperModel(STATE["model"], device=STATE["device"], compute_type=ct)
        STATE["ready"] = True
    except Exception as e:  # noqa
        STATE["error"] = repr(e)


def pcm16k(b):
    import numpy as np
    with wave.open(io.BytesIO(b)) as w:
        sr, ch, n = w.getframerate(), w.getnchannels(), w.getnframes()
        a = np.frombuffer(w.readframes(n), dtype="<i2").astype("float32") / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if sr != 16000:
        x = np.linspace(0, len(a), int(len(a) * 16000 / sr), endpoint=False)
        a = np.interp(x, np.arange(len(a)), a).astype("float32")
    return a


def transcribe(audio, lang):
    segs, info = MODEL[0].transcribe(audio, language=lang, word_timestamps=True, beam_size=5,
                                     vad_filter=False, condition_on_previous_text=False)
    text, words, ns = [], [], []
    for s in segs:
        text.append(s.text)
        ns.append(s.no_speech_prob)
        for w in (s.words or []):
            words.append({"w": w.word.strip(), "p": round(w.probability, 3), "s": round(w.start, 2),
                          "e": round(w.end, 2)})
    return {"text": "".join(text).strip(), "words": words, "no_speech": round(max(ns) if ns else 1.0, 3)}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj, code=200):
        b = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send(STATE)

    def do_POST(self):
        try:
            d = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode("utf-8"))
            if not STATE["ready"]:
                return self._send({"error": "not ready", "why": STATE["error"] or "loading"}, 503)
            t0 = time.time()
            audio = pcm16k(base64.b64decode(d["wav"]))
            out = {}
            langs = ["en", "ja"] if d.get("both") else [d.get("lang", "en")]
            with LOCK:
                for lg in langs:
                    out[lg] = transcribe(audio, lg)
            STATE["last_ms"] = int((time.time() - t0) * 1000)
            STATE["answers"] += 1
            out["ms"] = STATE["last_ms"]
            self._send(out)
        except Exception as e:  # noqa
            self._send({"error": repr(e)}, 500)


def watchdog():
    gone = 0
    while True:
        time.sleep(20)
        try:
            urllib.request.urlopen("http://127.0.0.1:7230/api/health", timeout=3)
            gone = 0
        except Exception:
            gone += 20
            if gone >= 120:
                os._exit(0)


if __name__ == "__main__":
    threading.Thread(target=load, daemon=True).start()
    threading.Thread(target=watchdog, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
