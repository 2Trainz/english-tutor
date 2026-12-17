"""English tutor server (127.0.0.1:7230). Stdlib only; run with:  python -I server.py

The English twin of the Japanese tutor: the learner's first language is Japanese, so the page speaks
Japanese and the content is English. See CORE.md first, then README.md.
"""
import json, os, re, sys, time, random, traceback, urllib.request, hashlib
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)  # -I leaves the script's folder off the path
import bands, day, picture, probe, speech  # noqa: E402

PORT = int(os.environ.get("ET_PORT", "7230"))
OLLAMA = os.environ.get("ET_OLLAMA", "http://127.0.0.1:11434")
MODEL = os.environ.get("ET_MODEL", "gemma4:12b")
LEARNER = os.environ.get("ET_LEARNER", "main")
SAFE = re.compile(r"[A-Za-z0-9_-]{1,32}")
LOG = os.path.join(ROOT, "tutor.log")
IRREG = {"went": "go", "gone": "go", "was": "be", "were": "be", "is": "be", "are": "be", "am": "be",
         "had": "have", "has": "have", "did": "do", "does": "do", "done": "do", "said": "say", "made": "make",
         "took": "take", "taken": "take", "came": "come", "saw": "see", "seen": "see", "knew": "know",
         "known": "know", "got": "get", "gotten": "get", "gave": "give", "given": "give", "found": "find",
         "thought": "think", "told": "tell", "became": "become", "left": "leave", "felt": "feel",
         "brought": "bring", "began": "begin", "begun": "begin", "kept": "keep", "held": "hold",
         "wrote": "write", "written": "write", "stood": "stand", "heard": "hear", "meant": "mean",
         "met": "meet", "ran": "run", "paid": "pay", "sat": "sit", "spoke": "speak", "spoken": "speak",
         "lay": "lie", "led": "lead", "grew": "grow", "grown": "grow", "lost": "lose", "fell": "fall",
         "fallen": "fall", "sent": "send", "built": "build", "understood": "understand", "drew": "draw",
         "drawn": "draw", "broke": "break", "broken": "break", "spent": "spend", "rose": "rise",
         "drove": "drive", "driven": "drive", "bought": "buy", "wore": "wear", "worn": "wear", "chose": "choose",
         "chosen": "choose", "ate": "eat", "eaten": "eat", "slept": "sleep", "taught": "teach", "caught": "catch",
         "fought": "fight", "won": "win", "sold": "sell", "flew": "fly", "flown": "fly", "drank": "drink",
         "swam": "swim", "sang": "sing", "children": "child", "men": "man", "women": "woman", "people": "people",
         "feet": "foot", "teeth": "tooth", "mice": "mouse", "better": "good", "best": "good", "worse": "bad",
         "worst": "bad", "hurt": "hurt", "lasted": "last"}


def log(*a):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
    except OSError:
        pass


def lemma(tok):
    words, _, _ = bands.bank()
    t = tok.lower().strip("'")
    if "w:" + t in words and not words["w:" + t].get("skip"):
        return "w:" + t
    if t in IRREG and "w:" + IRREG[t] in words:
        return "w:" + IRREG[t]
    if "w:" + t in words:
        return "w:" + t
    for suf, add in (("ies", "y"), ("ied", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("d", ""),
                     ("ing", ""), ("ing", "e"), ("er", ""), ("est", ""), ("ly", ""), ("'s", "")):
        if t.endswith(suf) and len(t) - len(suf) >= 2:
            st = t[: len(t) - len(suf)] + add
            if "w:" + st in words:
                return "w:" + st
            if len(st) > 2 and st[-1] == st[-2] and "w:" + st[:-1] in words:  # stopped -> stop
                return "w:" + st[:-1]
    return None


def word_panel(tok, learner=LEARNER):
    words, meta, pairs = bands.bank()
    wid = lemma(tok)
    if not wid:
        return {"found": False, "token": tok}
    w = words[wid]
    hist = picture.word_history(picture.pdir(learner, "en"), wid)
    my_pairs = [p for p in pairs if w["en"] in (p["a"], p["b"])][:4]
    return {"found": True, "token": tok, "id": wid, "en": w["en"], "ipa": w["ipa"], "syll": w["syll"],
            "arpa": w["arpa"], "pos": w["pos"], "rank": w["rank"], "band": bands.band_of(w["rank"], meta),
            "cue": w["cue"], "cues": w["cues"], "senses_en": w["senses_en"], "tags": w["tags"],
            "rivals": w["rivals"], "pairs": my_pairs,
            "history": [{"at": r["at"], "skill": r["skill"], "result": r["result"],
                         "fmt": r["cond"].get("fmt")} for r in hist[-12:]]}


def ollama_ok():
    try:
        with urllib.request.urlopen(OLLAMA + "/api/version", timeout=1.5):
            return True
    except Exception:
        return False


def ollama(prompt, timeout=90):
    body = json.dumps({"model": MODEL, "prompt": prompt, "stream": False,
                       "options": {"temperature": 0.2}}).encode("utf-8")
    req = urllib.request.Request(OLLAMA + "/api/generate", data=body, headers={"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read().decode("utf-8"))
    ms = int((time.time() - t0) * 1000)
    if ms > 5000:
        log("slow model call", ms, "ms")
    return d.get("response", "").strip()


def split_sentences(text):
    text = re.sub(r"\s+", " ", text.strip())
    parts = re.split(r"(?<=[.!?])\s+(?=[\"'A-Z0-9])", text)
    return [p for p in parts if p]


def make_text(d):
    text = d.get("text", "")
    if not text.strip():
        raise ValueError("empty text")
    tid = hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]
    sents = []
    for s in split_sentences(text):
        toks = []
        for m in re.finditer(r"[A-Za-z]+(?:'[A-Za-z]+)?|[^A-Za-z\s]+|\s+", s):
            t = m.group(0)
            toks.append({"t": t, "id": lemma(t) if t[0].isalpha() else None})
        sents.append({"en": s, "tokens": toks})
    out = {"id": tid, "title": d.get("title") or text[:30], "sentences": sents, "at": picture.now()}
    td = os.path.join(ROOT, "data", "texts")
    os.makedirs(td, exist_ok=True)
    with open(os.path.join(td, tid + ".json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    return out


def texts_list():
    td = os.path.join(ROOT, "data", "texts")
    out = []
    if os.path.isdir(td):
        for n in sorted(os.listdir(td)):
            if n.endswith(".json"):
                with open(os.path.join(td, n), encoding="utf-8") as f:
                    t = json.load(f)
                out.append({"id": t["id"], "title": t["title"], "n": len(t["sentences"])})
    return out


def events(learner, row):
    d = probe.learner_dir(learner)
    row = dict(row, at=picture.now())
    with open(os.path.join(d, "events.jsonl"), "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def load_json(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
        return json.load(f)


def qq_next(d):
    """Quick questions: yes/no by ear, one target word each, picked near the learner's hearing edge."""
    learner = d.get("learner", LEARNER)
    used = set(d.get("used", []))
    qs = [q for q in load_json("content/en/questions.json")["questions"] if q["id"] not in used]
    if not qs:
        return {"done": True}
    cv = probe.curve(learner, "hear", bool(d.get("dry")))
    edge, slope = (cv["edge"], cv["slope"]) if cv["n"] >= 8 else (bands.PRIOR["edge"], bands.PRIOR["slope"])
    ws = [max(0.05, bands.p_known(q["rank"], edge, slope) * (1 - bands.p_known(q["rank"], edge, slope)))
          for q in qs]
    q = random.choices(qs, weights=ws, k=1)[0]
    return {k: q[k] for k in ("id", "q", "rank")}


def qq_answer(d):
    learner = d.get("learner", LEARNER)
    q = {x["id"]: x for x in load_json("content/en/questions.json")["questions"]}[d["id"]]
    dk = d.get("answer") == "dk"
    right = (not dk) and (d.get("answer") == "yes") == q["a"]
    res = "missed" if dk or not right else "got"
    picture.add_evidence(picture.pdir(learner, "en", bool(d.get("dry"))), q["target"], "hear", res,
                         "quick-" + time.strftime("%Y-%m-%d"), "tool:quick",
                         {"task": "recognize", "dir": "meaning", "fmt": "choice", "ctx": "sentence",
                          "voice": d.get("voice", "windows")},
                         {"ms": int(d.get("ms", 0)), "replays": int(d.get("replays", 0)), "chance": 0.5,
                          "dk": dk, "guessed": bool(d.get("guessed"))}, "low",
                         note="yes/no: %s" % q["q"])
    return {"right": right, "dk": dk, "a": q["a"], "q": q["q"], "ja": q["ja"], "target": q["target"][2:]}


def diff_words(target, heard):
    tw = re.findall(r"[a-z']+", target.lower())
    hw = re.findall(r"[a-z']+", (heard or "").lower())
    # longest common subsequence to colour said / missing
    n, m = len(tw), len(hw)
    L = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            L[i][j] = L[i + 1][j + 1] + 1 if tw[i] == hw[j] else max(L[i + 1][j], L[i][j + 1])
    i = j = 0
    out = []
    while i < n and j < m:
        if tw[i] == hw[j]:
            out.append({"w": tw[i], "s": "said"}); i += 1; j += 1
        elif L[i + 1][j] >= L[i][j + 1]:
            out.append({"w": tw[i], "s": "missing"}); i += 1
        else:
            out.append({"w": hw[j], "s": "extra"}); j += 1
    out += [{"w": w, "s": "missing"} for w in tw[i:]] + [{"w": w, "s": "extra"} for w in hw[j:]]
    return out


def say_back(d):
    learner = d.get("learner", LEARNER)
    s = {x["id"]: x for x in load_json("content/en/sentences.json")["sentences"]}[d["id"]]
    heard = d.get("typed")
    if heard is None and d.get("wav"):
        h = speech.hear(d["wav"], "en")
        if h is None:
            return {"error": "listener", "why": "the listener isn't ready yet"}
        heard = h.get("text", "")
    diff = diff_words(s["en"], heard)
    tgt = [x for x in diff if x["w"] == s["target"] or lemma(x["w"]) == "w:" + s["target"]]
    said_target = any(x["s"] == "said" for x in tgt)
    picture.add_evidence(picture.pdir(learner, "en", bool(d.get("dry"))), "w:" + s["target"], "say",
                         "got" if said_target else "missed", "hearsay-" + time.strftime("%Y-%m-%d"),
                         "tool:hearsay", {"task": "recall", "dir": "form", "fmt": "say-back", "ctx": "sentence",
                                          "cold": False},
                         {"replays": int(d.get("replays", 0)), "x_said": heard, "x_typed": d.get("typed") is not None},
                         "low", note="say back: " + s["en"])
    events(learner, {"kind": "say_back", "sid": s["id"], "heard": heard,
                     "said": sum(1 for x in diff if x["s"] == "said"),
                     "of": len(re.findall(r"[a-z']+", s["en"].lower()))})
    return {"heard": heard, "diff": diff, "en": s["en"], "ja": s["ja"]}


def state(learner):
    b = probe.briefs(learner)
    d = picture.pdir(learner, "en")
    words, meta, _ = bands.bank()
    return {"learner": learner, "pending": [{"id": x["id"], "title": x["title"]} for x in b["pending"]],
            "done": [x["id"] for x in b["briefs"] if x["_done"]], "summary": picture.summary(d),
            "hear_curve": probe.curve(learner, "hear"), "read_curve": probe.curve(learner, "read"),
            "texts": texts_list(), "bank": {"n": meta["n"], "built": meta["built"]}}


def my_words(learner):
    words, _, _ = bands.bank()
    out = {}
    for r in picture.evidence(picture.pdir(learner, "en")):
        w = words.get(r["item"])
        if not w:
            continue
        o = out.setdefault(r["item"], {"id": r["item"], "en": w["en"], "ja": w["cue"]["show"], "rank": w["rank"],
                                       "n": 0, "got": 0.0, "by": {}, "last": None})
        o["n"] += 1
        o["got"] += r["score"]
        o["by"].setdefault(r["skill"], []).append(r["result"][0])
        o["last"] = r["at"]
    return sorted(out.values(), key=lambda o: o["last"] or "", reverse=True)


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj=None, raw=None, ctype="application/json; charset=utf-8"):
        b = raw if raw is not None else json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(b)

    def _static(self, name):
        with open(os.path.join(ROOT, "static", name), "rb") as f:
            self._send(200, raw=f.read(), ctype="text/html; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        path, qs = u.path, {k: v[0] for k, v in parse_qs(u.query).items()}
        learner = qs.get("learner", LEARNER)
        if not SAFE.fullmatch(learner):
            return self._send(400, {"error": "bad learner name"})
        try:
            if path in ("/", "/index.html"):
                return self._static("index.html")
            if path == "/probe":
                return self._static("probe.html")
            if path.startswith("/static/") and re.fullmatch(r"/static/[a-z_]+\.(js|css)", path):
                with open(os.path.join(ROOT, "static", path.rsplit("/", 1)[1]), "rb") as f:
                    ct = "text/javascript" if path.endswith(".js") else "text/css"
                    return self._send(200, raw=f.read(), ctype=ct + "; charset=utf-8")
            if path == "/api/health":
                words, meta, _ = bands.bank()
                return self._send(200, {"ok": True, "ollama": ollama_ok(), "model": MODEL,
                                        "hear": speech.hear_status(), "voice": "windows" if os.name == "nt" else "browser",
                                        "bank": {"n": meta["n"], "built": meta["built"]}, "port": PORT})
            if path == "/api/state":
                return self._send(200, state(learner))
            if path == "/api/words":
                return self._send(200, {"words": my_words(learner)})
            if path == "/api/word":
                return self._send(200, word_panel(qs["w"], learner))
            if path == "/api/text":
                with open(os.path.join(ROOT, "data", "texts", re.sub(r"[^0-9a-f]", "", qs["id"]) + ".json"),
                          encoding="utf-8") as f:
                    return self._send(200, json.load(f))
            if path == "/api/sentences":
                return self._send(200, load_json("content/en/sentences.json"))
            if path == "/api/audio":
                wav = speech.tts(qs["text"][:400], float(qs.get("rate", 1.0)))
                if not wav:
                    return self._send(503, {"error": "no voice here", "fallback": "browser"})
                return self._send(200, raw=wav, ctype="audio/wav")
            r = day.get(path, qs, learner)
            if r:
                return self._send(*r)
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(404, {"error": "missing: %s" % e})
        except Exception as e:  # noqa
            log("GET", path, traceback.format_exc())
            return self._send(500, {"error": repr(e)})

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            n = int(self.headers.get("Content-Length", 0))
            d = json.loads(self.rfile.read(n).decode("utf-8")) if n else {}
            learner = d.setdefault("learner", LEARNER)
            if not SAFE.fullmatch(str(learner)):
                return self._send(400, {"error": "bad learner name"})
            if path == "/api/probe/briefs":
                return self._send(200, probe.briefs(learner))
            if path == "/api/probe/next":
                return self._send(200, probe.next_item(d))
            if path == "/api/probe/answer":
                return self._send(200, probe.answer(d, speech.hear))
            if path == "/api/probe/end":
                return self._send(200, probe.end(d))
            if path == "/api/qq/next":
                return self._send(200, qq_next(d))
            if path == "/api/qq/answer":
                return self._send(200, qq_answer(d))
            if path == "/api/say_back":
                return self._send(200, say_back(d))
            if path == "/api/hear":
                h = speech.hear(d["wav"], d.get("lang", "en"))
                return self._send(200 if h is not None else 503, h or {"error": "listener not ready"})
            if path == "/api/text":
                try:
                    return self._send(200, make_text(d))
                except ValueError as e:
                    return self._send(400, {"error": str(e)})
            if path == "/api/translate":
                prompt = ("次の英文を自然な日本語に訳してください。訳文だけを出力してください。\n\n" + d["text"][:1500])
                try:
                    return self._send(200, {"ja": ollama(prompt), "model": MODEL, "machine": True})
                except Exception as e:  # noqa
                    return self._send(503, {"error": "local model unavailable", "why": repr(e)})
            if path in ("/api/log", "/api/clientlog"):
                events(learner, {"kind": path.rsplit("/", 1)[1], **{k: v for k, v in d.items() if k != "learner"}})
                return self._send(200, {"ok": True})
            r = day.post(path, d, learner, speech.hear, lemma)
            if r:
                return self._send(*r)
            return self._send(404, {"error": "not found"})
        except KeyError as e:
            return self._send(404, {"error": "missing: %s" % e})
        except Exception as e:  # noqa
            log("POST", path, traceback.format_exc())
            return self._send(500, {"error": repr(e)})


def main():
    os.makedirs(os.path.join(ROOT, "data"), exist_ok=True)
    bands.bank()
    log("server start on", PORT)
    if os.name == "nt":
        speech.hear_start()
    print("English tutor on http://127.0.0.1:%d/" % PORT, flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
