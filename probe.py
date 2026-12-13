"""Maps (probes): short sittings that a cloud model writes as brief JSON files, and this program runs.

Mirrors the Japanese tutor's probe.py for an English learner whose first language is Japanese.
A brief lives at data/learners/<learner>/en/probes/<id>.brief.json. The page asks /api/probe/next for
one item at a time, sends each answer to /api/probe/answer, and ends with /api/probe/end, which writes
<id>.result.json. Every item gets a prediction first, so the end screen can show what was expected.

Formats (part["format"]):
  word          hear (or read, with "skill": "read") an English word, pick its Japanese meaning of 4
  pick-word     see a Japanese meaning, pick the English word of 4 (written)
  say           see a Japanese meaning, say the English word (mic; T to type)
  tell-meaning  hear an English word, say its meaning in Japanese (mic; T to type)
  pairs         hear one word of a sound pair (r/l, b/v, ...), pick which of the two was said
  spot          hear an English sentence, pick which of 4 Japanese meanings was in it
"""
import json, os, random, time, re, unicodedata
import bands, picture

ROOT = os.path.dirname(os.path.abspath(__file__))
FORMATS = ("word", "pick-word", "say", "tell-meaning", "pairs", "spot")
_PENDING = {}   # qid -> item with its answer, kept server side


def learner_dir(learner="main", lang="en"):
    d = os.path.join(ROOT, "data", "learners", learner, lang)
    os.makedirs(os.path.join(d, "probes"), exist_ok=True)
    return d


def seed_briefs(learner="main"):
    """A new learner gets the starter briefs from content/en/briefs/ (only if they have none)."""
    pd = os.path.join(learner_dir(learner), "probes")
    if any(n.endswith(".brief.json") for n in os.listdir(pd)):
        return
    src = os.path.join(ROOT, "content", "en", "briefs")
    if not os.path.isdir(src):
        return
    for n in sorted(os.listdir(src)):
        if n.endswith(".brief.json"):
            with open(os.path.join(src, n), encoding="utf-8") as f:
                b = json.load(f)
            with open(os.path.join(pd, n), "w", encoding="utf-8", newline="\n") as f:
                json.dump(b, f, ensure_ascii=False, indent=1)


def briefs(learner="main"):
    seed_briefs(learner)
    pd = os.path.join(learner_dir(learner), "probes")
    out, pending = [], []
    for n in sorted(os.listdir(pd)):
        if not n.endswith(".brief.json"):
            continue
        with open(os.path.join(pd, n), encoding="utf-8") as f:
            b = json.load(f)
        b["_done"] = os.path.exists(os.path.join(pd, b["id"] + ".result.json"))
        out.append(b)
        if not b["_done"]:
            pending.append(b)
    return {"briefs": out, "pending": pending}


def load_brief(bid, learner="main"):
    p = os.path.join(learner_dir(learner), "probes", bid + ".brief.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def skill_of(part):
    f = part["format"]
    if f == "say":
        return "say"
    if f == "pick-word":
        return "read"
    if f in ("tell-meaning", "pairs", "spot"):
        return "hear"
    return part.get("skill", "hear")


def task_of(part):
    return "recall" if part["format"] in ("say", "tell-meaning") else "recognize"


def dir_of(part):
    return "form" if part["format"] in ("say", "pick-word") else "meaning"


def fmt_of(part):
    return {"pairs": "pair", "spot": "spot", "say": "free", "tell-meaning": "free"}.get(part["format"], "choice")


def chance_of(part):
    return {"pairs": 0.5, "say": 0.0, "tell-meaning": 0.0}.get(part["format"], 0.25)


def _sentences():
    p = os.path.join(ROOT, "content", "en", "sentences.json")
    with open(p, encoding="utf-8") as f:
        return json.load(f)["sentences"]


def curve(learner, skill, dry=False):
    d = picture.pdir(learner, "en", dry)
    rows = [r for r in picture.evidence(d) if r["skill"] == skill and r["item"].startswith("w:")]
    _, meta, _ = bands.bank()
    return bands.estimate(rows, meta)


def _pool(part, words, meta, learner, used, dry):
    lo, hi = part.get("bands", [0, len(meta["bands"]) - 1])
    fmt = part["format"]
    pool = []
    for w in words.values():
        if w.get("skip") or w["id"] in used:
            continue
        if "loan" in w.get("tags", []) and not part.get("loans"):
            continue
        if fmt == "say" and part.get("pinned_only", True) and not w.get("pinned"):
            continue
        b = bands.band_of(w["rank"], meta)
        if lo <= b <= hi:
            pool.append(w)
    if part.get("unseen"):
        seen = picture.last_seen(picture.pdir(learner, "en", dry))
        pool = [w for w in pool if w["id"] not in seen] or pool
    return pool


def _distractors(w, words, n=3, key="cue"):
    """Words of the same kind near the same rank, whose answer differs and isn't a rival."""
    same = [x for x in words.values() if x["id"] != w["id"] and not x.get("skip") and x["pos"] == w["pos"]
            and x["cue"]["show"] != w["cue"]["show"] and x["en"] not in w.get("rivals", [])
            and abs(x["rank"] - w["rank"]) < max(300, w["rank"] * 0.6)]
    random.shuffle(same)
    out, shown = [], {w["cue"]["show"] if key == "cue" else w["en"]}
    for x in same:
        v = x["cue"]["show"] if key == "cue" else x["en"]
        if v in shown:
            continue
        shown.add(v)
        out.append(x)
        if len(out) == n:
            break
    return out


def next_item(d):
    """d = {brief, part, used[], learner?, dry?} -> one item, or {"done": true} when the part has run out."""
    learner = d.get("learner", "main")
    dry = bool(d.get("dry"))
    brief = load_brief(d["brief"], learner)
    pi = int(d["part"])
    if pi >= len(brief["parts"]):
        return {"done": True, "end": True}
    part = brief["parts"][pi]
    used = set(d.get("used", []))
    if len(used) >= part.get("max_items", 40):
        return {"done": True}
    words, meta, pairs = bands.bank()
    fmt = part["format"]
    skill = skill_of(part)
    exp = part.get("expect", {})
    cv = curve(learner, skill, dry)
    edge = exp.get("edge") or (cv["edge"] if cv["n"] >= 8 else bands.PRIOR["edge"])
    slope = exp.get("slope") or (cv["slope"] if cv["n"] >= 8 else bands.PRIOR["slope"])
    ch = chance_of(part)
    item = None
    if fmt == "pairs":
        cands = [p for p in pairs if p["id"] not in used]
        lo, hi = part.get("bands", [0, 3])
        cands = [p for p in cands if lo <= bands.band_of(p["rank"], meta) <= hi] or cands
        if not cands:
            return {"done": True}
        p = random.choice(cands)
        said = random.choice([p["a"], p["b"]])
        choices = [p["a"], p["b"]]
        random.shuffle(choices)
        item = {"id": p["id"], "kind": "pair", "say": said, "choices": choices, "answer": choices.index(said),
                "contrast": p["contrast"], "rank": p["rank"]}
        pp = 0.5 + 0.4 * bands.p_known(p["rank"], edge, slope)
        why = "pair %s, rank %d" % (p["contrast"], p["rank"])
    elif fmt == "spot":
        sents = [s for s in _sentences() if ("w:" + s["target"]) not in used and ("w:" + s["target"]) in words]
        if part.get("words"):
            sents = [s for s in sents if "w:" + s["target"] in part["words"]]
        if not sents:
            return {"done": True}
        s = random.choice(sents)
        w = words["w:" + s["target"]]
        ds = _distractors(w, words)
        # a wrong choice must not be a word of the sentence
        toks = set(re.findall(r"[a-z]+", s["en"].lower()))
        ds = [x for x in ds if x["en"] not in toks][:3]
        opts = [w] + ds
        random.shuffle(opts)
        item = {"id": w["id"], "kind": "spot", "sentence": s["en"], "sentence_ja": s["ja"],
                "choices": [o["cue"]["show"] for o in opts], "answer": opts.index(w), "rank": w["rank"],
                "word": w["en"]}
        pp = ch + (1 - ch) * bands.p_known(w["rank"], edge, slope)
        why = "curve edge %d slope %.1f" % (edge, slope)
    else:
        if isinstance(part.get("same_as"), int):
            prev = [r["item"] for r in picture.evidence(picture.pdir(learner, "en", dry))
                    if r["session"] == brief["id"] and r.get("part") == part["same_as"]]
            pool = [words[i] for i in dict.fromkeys(prev) if i in words and i not in used]
            part = dict(part, words=[w["id"] for w in pool])
        elif part.get("words"):
            pool = [words[i] for i in part["words"] if i in words and i not in used]
        else:
            pool = _pool(part, words, meta, learner, used, dry)
        if not pool:
            return {"done": True}
        if part.get("words") or random.random() < EXPLORE_OR(part):
            w = random.choice(pool)
        else:
            # near the edge: weight by p(1-p)
            ws = [(bands.p_known(x["rank"], edge, slope)) for x in pool]
            ws = [max(1e-3, q * (1 - q)) for q in ws]
            w = random.choices(pool, weights=ws, k=1)[0]
        item = {"id": w["id"], "kind": fmt, "rank": w["rank"], "pos": w["pos"]}
        if fmt == "word":
            opts = [w] + _distractors(w, words)
            random.shuffle(opts)
            item.update({"say" if skill == "hear" else "show": w["en"],
                         "choices": [o["cue"]["show"] for o in opts], "answer": opts.index(w)})
        elif fmt == "pick-word":
            opts = [w] + _distractors(w, words, key="en")
            random.shuffle(opts)
            item.update({"cue": w["cue"]["show"], "choices": [o["en"] for o in opts], "answer": opts.index(w)})
        elif fmt == "say":
            item.update({"cue": w["cue"]["show"], "hint": w["en"][0] + "·" * (len(w["en"]) - 1),
                         "syll": w["syll"]})
        elif fmt == "tell-meaning":
            item.update({"say": w["en"]})
        pp = ch + (1 - ch) * bands.p_known(w["rank"], edge, slope)
        why = "curve edge %d slope %.1f" % (edge, slope)
    pd = picture.pdir(learner, "en", dry)
    pr = picture.predict(pd, item["id"], skill, pp, brief["id"],
                         {"task": task_of(part), "dir": dir_of(part), "fmt": fmt_of(part)}, why)
    qid = "q%x" % random.getrandbits(40)
    _PENDING[qid] = dict(item, pred=pr["id"], brief=brief["id"], part=pi, learner=learner, dry=dry,
                         asked=time.time())
    pub = {k: v for k, v in item.items() if k != "answer"}
    pub.update({"qid": qid, "format": fmt, "skill": skill, "n": len(used) + 1})
    return pub


def EXPLORE_OR(part):
    return part.get("explore", bands.EXPLORE)


def _kana(s):
    s = unicodedata.normalize("NFKC", s or "")
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in s)


def _edits(a, b):
    if abs(len(a) - len(b)) > 1:
        return 2
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def judge_say(word, heard):
    """Did the learner say the English word? match / rival / close / other / silent."""
    words, _, _ = bands.bank()
    toks = re.findall(r"[a-z']+", (heard or "").lower())
    if not toks:
        return "silent"
    w = word["en"]
    forms = {w, w + "s", w + "es", w + "ed", w + "d", w + "ing", w[:-1] + "ing", w[:-1] + "ies", w + "er", w + "ly"}
    if any(t in forms for t in toks):
        return "match"
    if any(t in word.get("rivals", []) for t in toks):
        return "rival"
    if len(w) >= 4 and any(_edits(t, w) == 1 for t in toks):
        return "close"
    return "other"


def judge_meaning(word, heard):
    """Did the learner give a Japanese meaning the dictionary accepts? match / other / silent."""
    h = _kana(heard).replace(" ", "")
    if not h:
        return "silent"
    for f in word.get("accept", []) + [word["cue"]["show"], word["cue"]["kana"]]:
        f2 = _kana(f)
        if f2 and len(f2) >= 1 and f2 in h:
            return "match"
        # verbs: dictionary form vs said stem (決める / 決めて)
        if len(f2) >= 3 and f2[:-1] in h:
            return "match"
    return "other"


def answer(d, hear_fn=None):
    """d = {qid, choice | dk | typed | wav(b64), ms, replays, guessed}. Returns the verdict and the right answer."""
    q = _PENDING.pop(d["qid"], None)
    if not q:
        raise KeyError("qid")
    brief = load_brief(q["brief"], q["learner"])
    part = brief["parts"][q["part"]]
    words, _, _ = bands.bank()
    fmt = part["format"]
    heard, verdict = None, None
    if d.get("dk"):
        result = "missed"
    elif fmt in ("say", "tell-meaning"):
        if d.get("heard") is not None:
            heard = d["heard"]  # what the listener heard, shown to the learner before they confirmed it
        elif d.get("typed") is not None:
            heard = d["typed"]
        elif d.get("wav") and hear_fn:
            h = hear_fn(d["wav"], "en" if fmt == "say" else "ja")
            heard = (h or {}).get("text", "")
        w = words[q["id"]]
        verdict = judge_say(w, heard) if fmt == "say" else judge_meaning(w, heard)
        result = {"match": "got", "close": "partial"}.get(verdict, "missed")
        if d.get("self_mark") in ("got", "partial", "missed"):
            result = d["self_mark"]  # the learner says the listener got it wrong
    else:
        result = "got" if int(d.get("choice", -1)) == q["answer"] else "missed"
    clean = {"ms": int(d.get("ms", 0)), "replays": int(d.get("replays", 0)), "chance": chance_of(part),
             "dk": bool(d.get("dk")), "guessed": bool(d.get("guessed"))}
    if heard is not None:
        clean.update({"x_said": heard, "x_verdict": verdict, "x_typed": d.get("typed") is not None})
    if d.get("self_mark"):
        clean["self_report"] = True
    cond = {"cold": True, "task": task_of(part), "dir": dir_of(part), "fmt": fmt_of(part),
            "ctx": "sentence" if fmt == "spot" else "isolated",
            "speed": "slow" if part.get("rate", 1) < 1 else "natural",
            "voice": d.get("voice", "windows") if skill_of(part) == "hear" else "none"}
    row = picture.add_evidence(picture.pdir(q["learner"], "en", q["dry"]), q["id"], skill_of(part), result,
                               q["brief"], "tool:probe", cond, clean, "medium",
                               note="%s %s" % (fmt, ("heard: " + heard) if heard else ""), pred=q["pred"],
                               part=q["part"])
    out = {"result": result, "verdict": verdict, "heard": heard, "evidence": row["id"]}
    if "answer" in q:
        out["answer"] = q["answer"]
    if q["id"] in words:
        w = words[q["id"]]
        out["word"] = {"en": w["en"], "ja": w["cue"]["show"], "kana": w["cue"]["kana"], "ipa": w["ipa"]}
    if fmt == "spot":
        out["sentence_ja"] = q.get("sentence_ja")
    return out


def end(d):
    learner = d.get("learner", "main")
    dry = bool(d.get("dry"))
    brief = load_brief(d["brief"], learner)
    pd = picture.pdir(learner, "en", dry)
    rows = [r for r in picture.evidence(pd) if r["session"] == brief["id"]]
    words, meta, _ = bands.bank()
    parts, review = [], []
    by_part = {}
    for r in rows:
        by_part.setdefault(r.get("part", 0), []).append(r)
        if r["result"] != "got":
            w = words.get(r["item"])
            review.append({"item": r["item"], "en": w["en"] if w else r["item"][2:],
                           "ja": w["cue"]["show"] if w else "", "result": r["result"], "dk": r["clean"].get("dk"),
                           "said": r["clean"].get("x_said"), "part": r.get("part")})
    for i, part in enumerate(brief["parts"]):
        pr = by_part.get(i, [])
        est = bands.estimate(pr, meta) if part["format"] not in ("pairs",) else {"edge": None, "range": None,
                                                                              "slope": None, "bands": []}
        n = len(pr)
        got = sum(r["score"] for r in pr)
        dk = sum(1 for r in pr if r["clean"].get("dk"))
        loans = [r for r in pr if "loan" in words.get(r["item"], {}).get("tags", [])]
        exp = part.get("expect", {})
        ex = []
        actual = {"got_rate": round(got / n, 2) if n else None, "dk_rate": round(dk / n, 2) if n else None,
                  "edge": est.get("edge")}
        for k, v in exp.items():
            if k in ("why",) or k not in actual or actual[k] is None:
                continue
            a = actual[k]
            if k == "edge":
                lo, hi = est.get("range") or [a, a]
                verdict = "held" if lo <= v <= hi else ("higher" if a > v else "lower")
            else:
                verdict = "held" if abs(a - v) <= 0.12 else ("higher" if a > v else "lower")
            ex.append({"what": k, "expected": v, "got": a, "n": n, "verdict": verdict,
                       "why": exp.get("why", {}).get(k, "")})
        sub = {}
        if part["format"] == "pairs":
            for r in pr:
                c = r["item"]
                sub.setdefault(c, None)
        parts.append({"part": i, "format": part["format"], "label": part.get("label", ""), "n": n,
                      "got": got, "dk": dk, "edge": est.get("edge"), "edge_range": est.get("range"),
                      "slope": est.get("slope"), "bands": est.get("bands", []), "loans": len(loans),
                      "expect": ex})
    # paired parts: same words, two ways
    compare = []
    for i, part in enumerate(brief["parts"]):
        j = part.get("same_as")
        if isinstance(j, int):
            a = {r["item"]: r["score"] for r in by_part.get(j, [])}
            b = {r["item"]: r["score"] for r in by_part.get(i, [])}
            both = [k for k in a if k in b]
            compare.append({"parts": [j, i], "n": len(both),
                            "both": sum(1 for k in both if a[k] >= 1 and b[k] >= 1),
                            "first_only": sum(1 for k in both if a[k] >= 1 > b[k]),
                            "second_only": sum(1 for k in both if b[k] >= 1 > a[k]),
                            "neither": sum(1 for k in both if a[k] < 1 and b[k] < 1)})
    res = {"brief": brief["id"], "session": brief["id"], "finished": picture.now(),
           "stopped": bool(d.get("stopped")), "minutes": d.get("minutes"), "items": len(rows), "parts": parts,
           "review": review, "compare": compare, "check": picture.check(pd, brief["id"]),
           "remark": d.get("remark", "")}
    if not dry:
        with open(os.path.join(learner_dir(learner), "probes", brief["id"] + ".result.json"), "w",
                  encoding="utf-8", newline="\n") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    return res
