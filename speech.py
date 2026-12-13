"""Voice and listener for the English tutor.

Voice (TTS): Windows' built-in System.Speech English voice, rendered by tools/tts_render.ps1 and cached
in data/tts/. No download is needed. If it can't run (not Windows, or no English voice), the server
answers 503 and the page falls back to the browser's own English voice (speechSynthesis).

Listener (STT): the same API as the Japanese tutor's hear.py. If a listener already answers on
127.0.0.1:7221 (the Japanese tutor's), it is used as is. Otherwise this program starts its own hear.py on
:7231 with the Python named by ET_HEAR_PY (default: the Japanese tutor's .venv-hear, which already has
faster-whisper and the model).
"""
import base64, hashlib, json, os, subprocess, sys, threading, time, urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
TTS_DIR = os.path.join(ROOT, "data", "tts")
HEAR_PORTS = (7221, 7231)
_start_lock = threading.Lock()
_last_start = [0.0]


def default_hear_py():
    return os.environ.get("ET_HEAR_PY") or os.path.join(
        os.path.dirname(ROOT), "japanese-tutor", ".venv-hear", "Scripts", "python.exe")


def tts(text, rate=1.0, voice=""):
    """Return wav bytes, or None when no voice can render here."""
    os.makedirs(TTS_DIR, exist_ok=True)
    key = hashlib.sha1(("win1|%s|%.2f|%s" % (voice, rate, text)).encode("utf-8")).hexdigest()
    out = os.path.join(TTS_DIR, key + ".wav")
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        with open(out, "rb") as f:
            return f.read()
    if os.name != "nt":
        return None
    txt = out + ".txt"
    with open(txt, "w", encoding="utf-8-sig") as f:
        f.write(text)
    # System.Speech Rate runs -10..10; 1.0 -> 0, 0.8 -> -2
    r = max(-10, min(10, int(round((rate - 1.0) * 10))))
    ps = os.path.join(ROOT, "tools", "tts_render.ps1")
    try:
        subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps,
                        "-TextFile", txt, "-OutFile", out, "-Rate", str(r), "-Voice", voice or ""],
                       timeout=30, capture_output=True, creationflags=0x08000000)
    except Exception:
        return None
    finally:
        try:
            os.remove(txt)
        except OSError:
            pass
    if os.path.exists(out) and os.path.getsize(out) > 1000:
        with open(out, "rb") as f:
            return f.read()
    return None


def _get(url, timeout=1.5):
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return None


def hear_status():
    for p in HEAR_PORTS:
        s = _get("http://127.0.0.1:%d/" % p)
        if s is not None:
            s["port"] = p
            s["shared"] = p == 7221
            return s
    return {"ready": False, "port": None, "why": "not running"}


def hear_start():
    """Start our own listener on :7231 if none answers. At most once per 30 s."""
    if hear_status().get("port"):
        return True
    with _start_lock:
        if time.time() - _last_start[0] < 30:
            return False
        _last_start[0] = time.time()
        py = default_hear_py()
        if not os.path.exists(py):
            return False
        log = open(os.path.join(ROOT, "data", "hear.err.log"), "ab")
        flags = 0x08000000 if os.name == "nt" else 0
        subprocess.Popen([py, "-I", os.path.join(ROOT, "hear.py"), "--port", "7231"], cwd=ROOT,
                         stdout=log, stderr=log, creationflags=flags)
        return True


def hear(wav_b64, lang="en"):
    """Send a base64 16 kHz mono 16-bit wav to the listener. Returns {"text", "words", "no_speech"} or None."""
    st = hear_status()
    if not st.get("port"):
        hear_start()
        return None
    body = json.dumps({"wav": wav_b64, "lang": lang, "both": False}).encode("utf-8")
    req = urllib.request.Request("http://127.0.0.1:%d/" % st["port"], data=body,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.loads(r.read().decode("utf-8"))
    except Exception:
        return None
    return d.get(lang) or d
