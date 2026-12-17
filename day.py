"""The day: lesson plans, the Today screen, and the steps the plan can call (Net, quick questions, review, hear & say).

The English twin of the Japanese tutor's day runner. The cloud model writes plans by hand into
data/learners/<learner>/en/plans/<id>.plan.json; this file only reads them, runs them and writes
<id>.result.json and <id>.return.md back for the cloud model. With no plan, a fixed order runs.
Nothing about any one learner belongs in this file. See AGENT.md for the plan format.
"""
import json, os, re, time, random, statistics, datetime
import bands, picture, probe

ROOT = os.path.dirname(os.path.abspath(__file__))
TYPED_MAX = 200          # a typed answer longer than this is cut, never stored whole
DAY_START_H = 4          # a study day runs 04:00 to 04:00
# tool: (title shown in Japanese, default minutes)
PLAN_TOOLS = {"warm": ("聞いて言う", 4), "ear": ("クイック質問", 3), "net": ("思い出す", 10),
              "review": ("復習", 6), "map": ("マップ", 25), "chat": ("チャットで", 15)}
SPINE = (("warm", 70), ("ear", 90), ("net", 80), ("review", 60))
LEVER_DEFAULT = "content/en/lever_default.json"


# ---------- files ----------

def ldir(learner):
    return probe.learner_dir(learner)


def plans_dir(learner):
    d = os.path.join(ldir(learner), "plans")
    os.makedirs(d, exist_ok=True)
    return d


def _read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _append(path, row):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _rows(path):
    return picture._read(path)


def content(rel, default=None):
    return _read_json(os.path.join(ROOT, rel), default if default is not None else {})


def day_of(t=None):
    t = t or datetime.datetime.now()
    return (t - datetime.timedelta(hours=DAY_START_H)).strftime("%Y-%m-%d")


def _at_day(at):
    try:
        return day_of(datetime.datetime.strptime(at[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return ""


def cut(s, n=TYPED_MAX):
    return (s or "")[:n]


# ---------- plans ----------

def plan_list(learner):
    d = plans_dir(learner)
    out = []
    for n in sorted(os.listdir(d)):
        if n.endswith(".plan.json"):
            p = _read_json(os.path.join(d, n), None)
            if isinstance(p, dict) and isinstance(p.get("steps"), list):
                p["_id"] = n[: -len(".plan.json")]
                out.append(p)
    return out


def plan_result(learner, pid, dry=False):
    return _read_json(os.path.join(plans_dir(learner), pid + (".dry" if dry else "") + ".result.json"),
                      {"steps": {}})


def plan_active(learner, dry=False):
    for p in plan_list(learner):
        if p.get("retired"):
            continue
        r = plan_result(learner, p["_id"], dry)
        if r.get("finished"):
            continue
        for i, s in enumerate(p["steps"]):
            if s.get("tool") in PLAN_TOOLS and not r["steps"].get(str(i), {}).get("end"):
                return p, r
    return None, None


def plan_step_open(learner, pid, step, tool, args, st, dry):
    """Does this step still have work in it after an end mark? (the step's own done rule)"""
    if dry:
        return False
    if tool == "review":
        spent = st.get("minutes", 0)
        return spent < float(args.get("minutes", PLAN_TOOLS["review"][1])) * 0.8 and bool(due_items(learner))
    if tool == "net":
        return bool(net_left(learner, args.get("words", []), pid, step))
    if tool == "map":
        b = args.get("brief")
        return bool(b) and not os.path.exists(os.path.join(ldir(learner), "probes", b + ".result.json"))
    return False


def plan_mark(learner, d, row):
    pid, step = d.get("plan"), d.get("step")
    if not pid or step is None or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", str(pid)):
        return
    dry = bool(d.get("dry"))
    plan = next((p for p in plan_list(learner) if p["_id"] == pid), None)
    if not plan or not (0 <= int(step) < len(plan["steps"])):
        return
    s = plan["steps"][int(step)]
    path = os.path.join(plans_dir(learner), pid + (".dry" if dry else "") + ".result.json")
    r = _read_json(path, {"steps": {}})
    r.setdefault("started", row["at"])
    st = r["steps"].setdefault(str(step), {})
    if row["phase"] == "start":
        st.setdefault("start", row["at"])
        st["last_start"] = row["at"]
    else:
        st["minutes"] = round(st.get("minutes", 0) + float(row.get("minutes") or 0), 2)
        for k in ("results", "used"):
            if row.get(k):
                st[k] = row[k]
        args = dict(s.get("args") or {}, minutes=s.get("minutes", PLAN_TOOLS.get(s.get("tool"), ("", 5))[1]))
        if s.get("tool") == "chat" and not d.get("chat_done"):
            st["left"] = "チャットでまだ「完了」が押されていない"
            st.pop("end", None)
        elif plan_step_open(learner, pid, int(step), s.get("tool"), args, st, dry):
            st["left"] = "まだ残りがある"
            st.pop("end", None)
        else:
            st["end"] = row["at"]
            st.pop("left", None)
        if d.get("stopped"):
            st["stopped"] = True
    valid = [i for i, x in enumerate(plan["steps"]) if x.get("tool") in PLAN_TOOLS]
    if valid and all(r["steps"].get(str(i), {}).get("end") for i in valid):
        r["finished"] = row["at"]
    _write_json(path, r)
    plan_return(learner, pid, dry)


def plan_fire(learner, d):
    pid, step = d.get("plan"), d.get("step")
    if not pid or step is None:
        return {"ok": False}
    path = os.path.join(plans_dir(learner), pid + (".dry" if d.get("dry") else "") + ".result.json")
    r = _read_json(path, {"steps": {}})
    st = r["steps"].setdefault(str(step), {})
    fired = st.setdefault("fired", [])
    key = (d.get("trigger"), d.get("line"))
    if any((f["trigger"], f.get("line")) == key for f in fired):
        return {"ok": True, "again": True}
    fired.append({"at": picture.now(), "trigger": d.get("trigger"), "line": d.get("line"),
                  "live": bool(d.get("live")), "values": d.get("values")})
    _write_json(path, r)
    plan_return(learner, pid, bool(d.get("dry")))
    return {"ok": True}


# ---------- day marks and notes ----------

def day_mark(learner, d):
    row = {"at": picture.now(), "day": day_of(), "block": str(d.get("block", ""))[:20],
           "phase": "start" if d.get("phase") == "start" else "end"}
    if row["phase"] == "end":
        row["minutes"] = round(max(0.0, min(240.0, float(d.get("minutes") or 0))), 2)
    if row["phase"] == "end" and d.get("finished"):
        row["finished"] = True
    for k in ("used", "results", "plan", "step"):
        if d.get(k) is not None:
            row[k] = d[k]
    if not d.get("dry"):
        _append(os.path.join(ldir(learner), "days.jsonl"), row)
    plan_mark(learner, d, row)
    return {"ok": True}


def note(learner, d):
    row = {"at": picture.now(), "where": cut(d.get("where"), 40), "block": cut(d.get("block"), 20),
           "plan": d.get("plan"), "step": d.get("step"), "text": cut(d.get("text"), 2000)}
    if not row["text"].strip():
        return {"ok": False, "error": "empty"}
    if not d.get("dry"):
        _append(os.path.join(ldir(learner), "notes.jsonl"), row)
    if row["plan"]:
        plan_return(learner, row["plan"], bool(d.get("dry")))
    return {"ok": True}


def done_today(learner):
    """Blocks ended today with no plan: minutes spent, and whether one ran to its end."""
    out = {}
    for r in _rows(os.path.join(ldir(learner), "days.jsonl")):
        if r.get("day") == day_of() and r.get("phase") == "end" and not r.get("plan"):
            o = out.setdefault(r["block"], {"minutes": 0.0, "finished": False})
            o["minutes"] += float(r.get("minutes") or 0)
            o["finished"] = o["finished"] or bool(r.get("finished"))
    return out


# ---------- Today ----------

def today_view(learner, d):
    dry = bool(d.get("dry"))
    budget = max(5, min(180, int(d.get("budget") or 30)))
    plan, res = plan_active(learner, dry)
    done_min = done_today(learner)
    blocks, done = [], []
    if plan:
        steps = plan["steps"]
        for i, s in enumerate(steps):
            tool = s.get("tool")
            if tool not in PLAN_TOOLS:
                continue
            st = res["steps"].get(str(i), {})
            title = s.get("title") or PLAN_TOOLS[tool][0]
            if st.get("end"):
                done.append({"id": tool, "title": title, "minutes": round(st.get("minutes", 0), 1), "step": i})
                continue
            mins = int(s.get("minutes") or PLAN_TOOLS[tool][1])
            b = {"id": tool, "title": title, "minutes": mins, "min": max(2, mins // 2), "value": 100 - i,
                 "why": s.get("why", ""), "plan": plan["_id"], "step": i, "args": s.get("args") or {},
                 "left": st.get("left")}
            if s.get("triggers") or (s.get("args") or {}).get("triggers"):
                b["triggers"] = s.get("triggers") or s["args"]["triggers"]
            blocks.append(b)
    else:
        for tool, value in SPINE:
            title, mins = PLAN_TOOLS[tool]
            dm = done_min.get(tool)
            if dm and (dm["finished"] or dm["minutes"] >= 0.5):
                done.append({"id": tool, "title": title, "minutes": round(dm["minutes"], 1)})
                continue
            args = {}
            if tool == "net":
                words = net_starter(learner)
                if not words:
                    continue
                args = {"words": words[:8]}
            if tool == "review" and not due_items(learner):
                continue
            blocks.append({"id": tool, "title": title, "minutes": mins, "min": max(2, mins // 2),
                           "value": value, "why": "", "args": args})
    for b in blocks:   # what each step needs, filled now so the page doesn't wait twice
        a = b["args"]
        if b["id"] == "warm":
            b["sentences"] = a.get("sentences") or warm_pick(learner, int(a.get("n") or 6))
            b["hearings"] = int(a.get("hearings") or 1)
        elif b["id"] == "net":
            b["net"] = net_items(learner, a, b.get("plan"), b.get("step"))
        elif b["id"] == "review":
            b["due"] = due_items(learner)
    # the dial: drop the least valued until the minimums fit, then scale between min and minutes
    spent = sum(x["minutes"] for x in done)
    left = max(0, budget - spent)
    keep = list(blocks)
    while keep and sum(x["min"] for x in keep) > left:
        keep.remove(min(keep, key=lambda x: x["value"]))
    full = sum(x["minutes"] for x in keep)
    if keep and full > left:
        spare = left - sum(x["min"] for x in keep)
        extra = full - sum(x["min"] for x in keep)
        for x in keep:
            x["minutes"] = round(x["min"] + (x["minutes"] - x["min"]) * (spare / extra if extra else 0), 1)
    pace = review_pace(learner)
    for x in keep:
        if x["id"] == "review":
            x["fits"] = max(3, int(x["minutes"] * 60 / pace))
    out = {"day": day_of(), "budget": budget, "spent": round(spent, 1), "left": round(left, 1),
           "blocks": keep, "dropped": [x["title"] for x in blocks if x not in keep], "done": done,
           "next": keep[0] if keep else None}
    if plan:
        out["plan"] = {"id": plan["_id"], "priority": plan.get("priority", ""), "why": plan.get("why", "")}
    return out


# ---------- hear & say (warm) ----------

def warm_pick(learner, n=6):
    sents = content("content/en/sentences.json", {"sentences": []})["sentences"]
    used = set()
    for r in _rows(os.path.join(ldir(learner), "days.jsonl")):
        used.update(r.get("used") or [])
    fresh = [s for s in sents if s["id"] not in used] or sents
    random.shuffle(fresh)
    return [{"id": s["id"], "en": s["en"], "ja": s["ja"]} for s in fresh[:n]]


# ---------- Net: say the English word the clues point to ----------

def net_cues():
    return content("content/en/net_cues.json", {}).get("words", {})


def lever(learner=None):
    return content(LEVER_DEFAULT, {"tokens": []})


def _net_rows(learner, dry=False):
    p = os.path.join(ldir(learner), "net.dry.jsonl" if dry else "net.jsonl")
    return _rows(p)


def net_saved(learner, pid=None, step=None, dry=False):
    out = set()
    for r in _net_rows(learner, dry):
        if pid is None or (r.get("plan") == pid and r.get("step") == step):
            out.add(r["w"])
    return out


def net_starter(learner):
    """Without a plan: clue words never netted, in the file's order."""
    seen = net_saved(learner)
    return [w for w in net_cues() if w not in seen]


def net_left(learner, words, pid, step):
    saved = net_saved(learner, pid, step) if pid else net_saved(learner)
    return [w for w in words if w not in saved]


def _hints(en):
    return [{"kind": "first", "text": "最初の文字は「%s」" % en[0]},
            {"kind": "count", "text": "%d文字・%d音節" % (len(en), bands.bank()[0].get("w:" + en, {}).get("syll", 1))}]


ANGLE_ORDER = {"en": 0, "mix": 1, "ja": 2}


def net_items(learner, args, pid=None, step=None):
    words, _, _ = bands.bank()
    cues = net_cues()
    want = args.get("words") or []
    left = net_left(learner, want, pid, step) if pid else [w for w in want if w not in net_saved(learner)]
    angles = args.get("angles")
    out = []
    for wid in left[:40]:
        w = words.get(wid)
        c = (args.get("cues") or {}).get(wid) or cues.get(wid, {}).get("cues")
        if not w or not c:
            continue
        c = [x for x in c if not angles or x["angle"] in angles]
        c.sort(key=lambda x: ANGLE_ORDER.get(x["lang"], 1))      # English first, Japanese last
        out.append({"w": wid, "cues": [{"angle": x["angle"], "lang": x["lang"], "text": x["text"]} for x in c],
                    "hints": _hints(w["en"]), "show": w["en"], "ipa": w["ipa"],
                    "ja": w["cue"]["show"], "rivals": w.get("rivals", [])})
    return out


def _forms(en):
    f = {en, en + "s", en + "es", en + "ed", en + "d", en + "ing", en + "er", en + "ly"}
    if en.endswith("e"):
        f |= {en[:-1] + "ing", en[:-1] + "ed"}
    if en.endswith("y"):
        f |= {en[:-1] + "ies", en[:-1] + "ied"}
    return f


def net_judge(learner, d, hear_fn=None, lemma_fn=None):
    words, _, pairs = bands.bank()
    wid = d.get("w")
    w = words.get(wid)
    if not w:
        return {"error": "unknown word"}
    heard = d.get("typed")
    if heard is not None:
        heard = cut(heard)
    elif d.get("wav") and hear_fn:
        h = hear_fn(d["wav"], "en")
        if h is None:
            return {"error": "listener", "why": "the listener didn't answer"}
        heard = h.get("text", "")
    heard = heard or ""
    toks = re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", heard)
    japanese = bool(re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", heard))
    said = []
    for t in toks:
        x = (lemma_fn(t) if lemma_fn else None) or ("w:" + t.lower())
        if x not in said:
            said.append(x)
    forms = _forms(w["en"])
    hit = wid in said or any(t.lower() in forms for t in toks)
    rivals = set(w.get("rivals", [])) | {p["a"] if p["b"] == w["en"] else p["b"] for p in pairs
                                         if w["en"] in (p["a"], p["b"])}
    near = [s for s in said if s != wid and (s[2:] in rivals or
            (len(w["en"]) >= 4 and probe._edits(s[2:], w["en"]) == 1))]
    content_said = [s for s in said if not words.get(s, {}).get("skip")]
    if hit:
        verdict = "hit" if len(content_said) <= 1 else "in_list"
    elif near:
        verdict = "near"
    elif not toks:
        verdict = "nothing"
    else:
        verdict = "miss"
    return {"verdict": verdict, "heard": heard, "said": [s[2:] for s in content_said],
            "near": [s[2:] for s in near], "japanese": japanese}


def net_save(learner, d):
    dry = bool(d.get("dry"))
    wid = d.get("w")
    words, _, _ = bands.bank()
    if wid not in words:
        return {"error": "unknown word"}
    toks = {t["key"]: t for t in lever().get("tokens", [])}
    place = str(d.get("place", ""))
    if place not in toks:
        return {"error": "place it first"}
    tries = [{"said": cut(t.get("said"), 120), "verdict": str(t.get("verdict", ""))[:10],
              "cue": int(t.get("cue", 0)), "self": t.get("self")} for t in (d.get("tries") or [])[:12]]
    came = d.get("came")          # index of the cue showing when it came, or None if it never came
    told = bool(d.get("told"))
    row = {"at": picture.now(), "w": wid, "plan": d.get("plan"), "step": d.get("step"),
           "trail": [str(x)[:10] for x in (d.get("trail") or [])[:12]], "tries": tries,
           "warmth": [str(x)[:5] for x in (d.get("warmth") or [])[:12]],
           "came": came if isinstance(came, int) else None, "told": told, "hints": int(d.get("hints", 0)),
           "place": place, "pile": toks[place]["pile"], "ms": int(d.get("ms", 0))}
    _append(os.path.join(ldir(learner), "net.dry.jsonl" if dry else "net.jsonl"), row)
    got = row["came"] is not None and not told
    picture.add_evidence(picture.pdir(learner, "en", dry), wid, "say", "got" if got else "missed",
                         "net-" + day_of(), "tool:net",
                         {"task": "recall", "dir": "form", "fmt": "free", "ctx": "isolated", "cold": True},
                         {"ms": row["ms"], "self_report": any(t.get("self") == "had" for t in tries)},
                         "medium" if got else "low",
                         note="net: came at clue %s%s; placed %s" % (came, " after hints" if row["hints"] else "",
                                                                     toks[place]["pile"]))
    if not got or toks[place]["pile"] == "far":
        review_add(learner, wid, "net", dry)
    return {"ok": True, "left": len(net_left(learner, d.get("words") or [], d.get("plan"), d.get("step")))
            if d.get("words") else None}


# ---------- review ----------

STEPS_DAYS = (0, 1, 3, 7, 14, 30, 60)


def _review_path(learner, dry):
    return os.path.join(ldir(learner), "review.dry.json" if dry else "review.json")


def review_add(learner, wid, via, dry=False):
    p = _review_path(learner, dry)
    r = _read_json(p, {})
    r[wid] = {"due": day_of(), "step": 0, "via": via, "added": r.get(wid, {}).get("added", picture.now())}
    _write_json(p, r)


def due_items(learner, dry=False):
    words, _, _ = bands.bank()
    r = _read_json(_review_path(learner, dry), {})
    today = day_of()
    out = [{"w": k, "en": words[k]["en"], "ja": words[k]["cue"]["show"], "ipa": words[k]["ipa"],
            "via": v.get("via")} for k, v in sorted(r.items(), key=lambda kv: kv[1]["due"])
           if v["due"] <= today and k in words]
    return out


def review_save(learner, d):
    dry = bool(d.get("dry"))
    p = _review_path(learner, dry)
    r = _read_json(p, {})
    wid = d.get("w")
    if wid not in r:
        return {"error": "not in review"}
    knew = d.get("ans") == "knew"
    st = r[wid]["step"] + 1 if knew else 0
    st = min(st, len(STEPS_DAYS) - 1)
    r[wid]["step"] = st
    # knew it: wait longer each time; missed it: tomorrow, not again this sitting
    r[wid]["due"] = (datetime.datetime.strptime(day_of(), "%Y-%m-%d") +
                     datetime.timedelta(days=max(1, STEPS_DAYS[st]) if knew else 1)).strftime("%Y-%m-%d")
    _write_json(p, r)
    picture.add_evidence(picture.pdir(learner, "en", dry), wid, "hear", "got" if knew else "missed",
                         "review-" + day_of(), "tool:review",
                         {"task": "recognize", "dir": "meaning", "fmt": "self-check", "ctx": "isolated"},
                         {"ms": int(d.get("ms", 0)), "replays": int(d.get("replays", 0)), "self_report": True},
                         "low", note="review by ear, self-checked")
    return {"ok": True, "due": r[wid]["due"]}


def review_pace(learner):
    rows = [r for r in picture.evidence(picture.pdir(learner, "en")) if r.get("source") == "tool:review"]
    gaps = [r["clean"].get("ms", 0) / 1000 for r in rows[-60:] if r["clean"].get("ms")]
    return max(8.0, min(90.0, statistics.median(gaps) + 4)) if len(gaps) >= 5 else 20.0


# ---------- quick questions: grammar by ear, made only of words the learner knows ----------

QUICK_MIX = {1: (1, 0, 0), 2: (.6, .4, 0), 3: (.4, .4, .2)}
LEVEL_FLOORS = (500, 1000, 2000, 4000, 8000)
NEG_Q = re.compile(r"\b(isn't|aren't|wasn't|weren't|don't|doesn't|didn't|won't|can't|couldn't|haven't|hasn't|"
                   r"hadn't|shouldn't|wouldn't|not)\b", re.I)


def quick_bank():
    return content("content/en/syntax_questions.json", {"questions": [], "gloss": {}})


def split_q(q):
    m = re.match(r"(.+?[.!])\s+(.+\?)\s*$", q.strip())
    return (m.group(1), m.group(2)) if m else (q, "")


def _quick_rows(learner):
    return _rows(os.path.join(ldir(learner), "quick.jsonl"))


def quick_level(learner):
    rows = _quick_rows(learner)
    L = 1
    while L < 3:
        at = [r for r in rows if r.get("level") == L and not (not r.get("right") and r.get("unknown"))][-6:]
        if len(at) >= 6 and sum(1 for r in at if r.get("right")) >= 5:
            L += 1
        else:
            break
    return L


def quick_common_rank(learner):
    """How far down the frequency list a word counts as known by ear: from the hearing curve when it has
    enough answers, else 2000 (roughly the words met in school English)."""
    cv = probe.curve(learner, "hear")
    if cv.get("n", 0) < 8:
        return 2000
    floor = LEVEL_FLOORS[0]
    for r in LEVEL_FLOORS:
        if bands.p_known(r, cv["edge"], cv["slope"]) >= 0.6:
            floor = r
    return floor


def _known_sets(learner):
    got, missed = set(), set()
    last = {}
    for r in picture.evidence(picture.pdir(learner, "en")):
        last[r["item"]] = r["result"]
    for k, v in last.items():
        (got if v == "got" else missed).add(k)
    rv = set(_read_json(_review_path(learner, False), {}))
    return got, missed | rv


def _base(t, words):
    """A content word under an inflected form the bank keeps as its own skipped row (called -> call)."""
    t = t.lower()
    for suf, add in (("ied", "y"), ("ies", "y"), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e"), ("es", ""), ("s", "")):
        if t.endswith(suf) and len(t) - len(suf) >= 2:
            st = t[: len(t) - len(suf)] + add
            for c in (st, st[:-1] if len(st) > 2 and st[-1] == st[-2] else None):
                w = words.get("w:" + c) if c else None
                if w and not w.get("skip"):
                    return "w:" + c
    return None


def quick_tokens(text, lemma_fn):
    words, _, _ = bands.bank()
    out = []
    for t in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", text):
        wid = lemma_fn(t)
        if wid and words[wid].get("skip"):
            wid = _base(t, words) or wid
        w = words.get(wid) if wid else None
        out.append({"s": t, "w": wid, "content": bool(w and not w.get("skip") and
                                                         w["pos"] in ("noun", "verb", "adj", "adv"))})
    return out


def quick_unknown(learner, item, lemma_fn, common=None, sets=None):
    """Content words in the question that the learner may not know (empty = fine to ask)."""
    words, _, _ = bands.bank()
    common = common or quick_common_rank(learner)
    got, missed = sets or _known_sets(learner)
    stmt, qn = split_q(item["q"])
    a, b = quick_tokens(stmt, lemma_fn), quick_tokens(qn, lemma_fn)
    both = {t["w"] for t in a} & {t["w"] for t in b}
    new = {"w:" + x.lower() for x in item.get("new", [])}
    bad = []
    for t in a + b:
        wid = t["w"]
        if not t["content"] or wid in both or wid in new:
            continue
        w = words[wid]
        known = wid in got or "loan" in w.get("tags", []) or (w["rank"] <= common and wid not in missed)
        if not known and w["en"] not in bad:
            bad.append(w["en"])
    return bad


def quick_words(item, lemma_fn, gloss):
    """The question word by word, for the chips on the answer screen. Names get no chip."""
    words, _, _ = bands.bank()
    out = []
    starts = {m.start() for m in re.finditer(r"(?:^|[.?!]\s+)([A-Za-z])", item["q"])} | {0}
    pos = 0
    for t in quick_tokens(item["q"], lemma_fn):
        at = item["q"].find(t["s"], pos)
        pos = at + len(t["s"])
        name = t["s"][0].isupper() and (t["s"] in item.get("new", []) or not any(abs(at - x) <= 2 for x in starts))
        w = words.get(t["w"]) if t["w"] else None
        base = w["en"] if w and t["content"] and not name else ""
        out.append({"s": t["s"], "base": base, "ipa": w["ipa"] if base else "",
                    "ja": (gloss.get(base) or (w["cue"]["show"] if w else ""))[:30] if base else ""})
    return out


def quick_plan(learner, d, lemma_fn):
    bank = quick_bank()
    n = max(4, min(15, int(d.get("n") or 8)))
    L = quick_level(learner)
    rows = _quick_rows(learner)
    last = {}
    for r in rows:
        last[r["q"]] = r
    today = datetime.datetime.strptime(day_of(), "%Y-%m-%d")

    def due(q):
        r = last.get(q["id"])
        if not r:
            return True
        if r.get("right"):
            return False
        return (today - datetime.datetime.strptime(_at_day(r["at"]) or day_of(), "%Y-%m-%d")).days >= 3

    common = quick_common_rank(learner)
    sets = _known_sets(learner)
    pool = [q for q in bank["questions"] if not q.get("skip") and q.get("level", 1) <= L and due(q)
            and not quick_unknown(learner, q, lemma_fn, common, sets)]
    random.shuffle(pool)
    by = {k: [q for q in pool if q.get("level", 1) == k] for k in (1, 2, 3)}
    pick = []
    for k, share in zip((1, 2, 3), QUICK_MIX[L]):
        pick += by[k][: round(n * share)]
    rest = [q for q in pool if q not in pick]
    pick += rest[: n - len(pick)]
    pick = pick[:n]
    easy = sorted([q for q in pick if q.get("level", 1) < max(1, L)] or [], key=lambda q: q["level"])
    hard = [q for q in pick if q not in easy]
    order = easy[:2] + hard + easy[2:]
    items = []
    for q in order:
        stmt, qn = split_q(q["q"])
        items.append({"id": q["id"], "q": q["q"], "statement": stmt, "question": qn, "a": q["a"],
                      "level": q.get("level", 1), "point": q.get("point", ""), "ja": q.get("ja", ""),
                      "why": q.get("why", ""), "words": quick_words(q, lemma_fn, bank.get("gloss", {}))})
    return {"items": items, "level": L, "left": len(pool), "common": common, "kind": "syntax"}


def quick_save(learner, d, lemma_fn):
    if d.get("dry"):
        return {"ok": True, "dry": True}
    bank = {q["id"]: q for q in quick_bank()["questions"]}
    words, _, _ = bands.bank()
    saved = 0
    for r in (d.get("rows") or [])[:30]:
        q = bank.get(r.get("q"))
        if not q:
            continue
        ans = r.get("ans") if r.get("ans") in ("yes", "no", "idk") else "idk"
        right = ans != "idk" and (ans == "yes") == q["a"]
        unknown = [u for u in (r.get("unknown") or []) if "w:" + str(u).lower() in words][:8]
        row = {"at": picture.now(), "kind": "syntax", "q": q["id"], "point": q.get("point", "")[:80],
               "level": q.get("level", 1), "ans": ans, "right": right, "replays": int(r.get("replays", 0)),
               "ms": int(r.get("ms", 0)), "flipped": bool(r.get("flipped")), "guessed": bool(r.get("guessed"))}
        if unknown:
            row["unknown"] = unknown
        _append(os.path.join(ldir(learner), "quick.jsonl"), row)
        for u in unknown:
            picture.add_evidence(picture.pdir(learner, "en"), "w:" + u.lower(), "hear", "missed",
                                 "quick-" + day_of(), "tool:quick",
                                 {"task": "recognize", "dir": "meaning", "fmt": "self-check", "ctx": "sentence"},
                                 {"self_report": True}, "low", note="quick questions: didn't know it by ear")
            review_add(learner, "w:" + u.lower(), "quick")
        saved += 1
    return {"ok": True, "saved": saved, "level": quick_level(learner)}


# ---------- the return file the cloud model reads ----------

def _between(rows, a, b):
    return [r for r in rows if r.get("at", "") >= (a or "") and (not b or r.get("at", "") <= b)]


def plan_return(learner, pid, dry=False):
    plan = next((p for p in plan_list(learner) if p["_id"] == pid), None)
    if not plan:
        return None
    r = plan_result(learner, pid, dry)
    L = ldir(learner)
    notes = [n for n in _rows(os.path.join(L, "notes.jsonl")) if n.get("plan") == pid]
    valid = [i for i, s in enumerate(plan["steps"]) if s.get("tool") in PLAN_TOOLS]
    ended = sum(1 for i in valid if r["steps"].get(str(i), {}).get("end"))
    out = ["# Session return: %s%s" % (pid, " [DRY RUN]" if dry else ""), "",
           "Priority: %s" % plan.get("priority", ""), "Why: %s" % plan.get("why", ""),
           "Started %s · finished %s · steps ended: %d of %d" % (r.get("started", "-"), r.get("finished", "-"),
                                                               ended, len(valid)), "",
           "## The learner's notes (their words, first)"]
    out += ["- (%s, %s, step %s) %s" % (n["at"][11:16], n.get("block"), n.get("step"), n["text"]) for n in notes] or ["- none"]
    out += ["", "## Steps"]
    net = _net_rows(learner, dry)
    quick = _quick_rows(learner)
    evid = picture.evidence(picture.pdir(learner, "en", dry))
    for i, s in enumerate(plan["steps"]):
        tool = s.get("tool")
        st = r["steps"].get(str(i), {})
        state = ("done" if st.get("end") and not st.get("stopped") else "ended early (moved on)" if st.get("stopped")
                 else "started, not ended" if st.get("start") else "not reached")
        if tool not in PLAN_TOOLS:
            state = "unknown tool, skipped"
        out.append("### %d. %s [%s] · %s · %s min" % (i + 1, s.get("title") or PLAN_TOOLS.get(tool, (tool,))[0],
                                                       tool, state, st.get("minutes", 0)))
        if s.get("why"):
            out.append("(planned because: %s)" % s["why"])
        a, b = st.get("start"), st.get("end")
        if tool == "net":
            rows = [x for x in net if x.get("plan") == pid and x.get("step") == i]
            for x in rows:
                out.append("- %s: %s · placed %s%s" % (x["w"][2:], "came at clue %d" % x["came"] if x["came"] is not None
                                                       else "told", x["pile"], " · hints %d" % x["hints"] if x["hints"] else ""))
        elif tool == "ear" and a:
            rows = _between(quick, a, b)
            if rows:
                out.append("- syntax: %d right of %d · idk %d · not right %d · level now %d" % (
                    sum(1 for x in rows if x["right"]), len(rows), sum(1 for x in rows if x["ans"] == "idk"),
                    sum(1 for x in rows if not x["right"] and x["ans"] != "idk"), quick_level(learner)))
                out += ["- missed %s: %s (level %d)" % (x["q"], x["point"], x["level"]) for x in rows if not x["right"]]
        elif tool == "warm":
            for x in st.get("results") or []:
                out.append("- %s → heard \"%s\" (%s of %s words)" % (x.get("en"), x.get("heard", ""), x.get("said"), x.get("of")))
        elif tool == "review" and a:
            rows = [x for x in _between(evid, a, b) if x.get("source") == "tool:review"]
            if rows:
                out.append("- review: knew %d of %d" % (sum(1 for x in rows if x["result"] == "got"), len(rows)))
        if st.get("left"):
            out.append("- left: %s" % st["left"])
        for f in st.get("fired", []):
            out.append("- trigger %s fired on line %s (%s)" % (f["trigger"], f.get("line"), "LIVE" if f["live"] else "test"))
        out.append("")
    path = os.path.join(plans_dir(learner), pid + (".dry" if dry else "") + ".return.md")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(out) + "\n")
    return path


# ---------- routes ----------

def post(path, d, learner, hear_fn, lemma_fn):
    """Returns (status, body) for the day routes, or None if the path isn't one of them."""
    if path == "/api/today":
        return 200, today_view(learner, d)
    if path == "/api/day/mark":
        return 200, day_mark(learner, d)
    if path == "/api/note":
        r = note(learner, d)
        return (200 if r.get("ok") else 400), r
    if path == "/api/plan/fire":
        return 200, plan_fire(learner, d)
    if path == "/api/net/items":
        return 200, {"items": net_items(learner, d, d.get("plan"), d.get("step"))}
    if path == "/api/net/judge":
        r = net_judge(learner, d, hear_fn, lemma_fn)
        return (503 if r.get("error") == "listener" else 400 if r.get("error") else 200), r
    if path == "/api/net/save":
        r = net_save(learner, d)
        return (400 if r.get("error") else 200), r
    if path == "/api/quick/plan":
        return 200, quick_plan(learner, d, lemma_fn)
    if path == "/api/quick/save":
        return 200, quick_save(learner, d, lemma_fn)
    if path == "/api/review/save":
        r = review_save(learner, d)
        return (400 if r.get("error") else 200), r
    if path == "/api/warm/pick":
        return 200, {"sentences": warm_pick(learner, int(d.get("n") or 6))}
    return None


def get(path, qs, learner):
    if path == "/api/lever":
        return 200, lever(learner)
    if path == "/api/review/due":
        return 200, {"due": due_items(learner)}
    return None
