"""The learner picture: what the program has seen a learner do, and what the cloud model expects.

Mirrors the Japanese tutor's picture.py. Everything is append-only JSONL under
data/learners/<learner>/<lang>/picture/. A wrong row is never edited: correct_evidence()
appends a row that corrects it, and that row must name its basis (the learner's words, data, or an undo).
Nothing about any one learner belongs in this file.
"""
import json, os, sys, time, random, math

ROOT = os.path.dirname(os.path.abspath(__file__))
SKILLS = ("read", "hear", "say", "write")
TASKS = ("recognize", "recall")
DIRS = ("meaning", "form")
RESULTS = {"got": 1.0, "partial": 0.5, "missed": 0.0}
TRUST = ("high", "medium", "low")
COND_KEYS = {"cold": (True, False), "task": TASKS, "dir": DIRS,
             "ctx": ("isolated", "sentence", "story", "talk", "chat"),
             "speed": ("slow", "natural"),
             "fmt": ("choice", "spot", "pair", "self-check", "self-rating", "free", "say-back", "dictation"),
             "voice": ("windows", "browser", "recording", "human", "none"),
             "after": ("missed-by-ear", "missed-cold")}
CLEAN_KEYS = ("ms", "replays", "chance", "guessed", "dk", "self_report")
BASIS_KINDS = ("words", "data", "undo")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def new_id(prefix):
    return prefix + time.strftime("%y%m%d%H%M%S") + "%04x" % random.getrandbits(16)


def pdir(learner="main", lang="en", dry=False):
    d = os.path.join(ROOT, "data", "learners", learner, lang, "picture")
    if dry:
        d = os.path.join(d, "dry")
    os.makedirs(d, exist_ok=True)
    return d


def _append(path, row):
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def _read(path):
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
    return out


def _check(cond, clean):
    for k, v in (cond or {}).items():
        if k.startswith("x_"):
            continue
        if k not in COND_KEYS:
            raise ValueError("unknown cond key: %s" % k)
        if v is not None and v not in COND_KEYS[k]:
            raise ValueError("bad cond %s=%r" % (k, v))
    for k in (clean or {}):
        if not k.startswith("x_") and k not in CLEAN_KEYS:
            raise ValueError("unknown clean key: %s" % k)


def add_evidence(d, item, skill, result, session, source, cond=None, clean=None, trust="medium", note="",
                 pred=None, part=None, tool=None):
    if skill not in SKILLS:
        raise ValueError("skill")
    if result not in RESULTS:
        raise ValueError("result")
    if trust not in TRUST:
        raise ValueError("trust")
    _check(cond, clean)
    row = {"id": new_id("e"), "v": 1, "at": now(), "source": source, "session": session, "item": item,
           "skill": skill, "result": result, "score": RESULTS[result], "cond": cond or {}, "clean": clean or {},
           "trust": trust, "note": note}
    if pred:
        row["pred"] = pred
    if part is not None:
        row["part"] = part
    if tool:
        row["tool"] = tool
    _append(os.path.join(d, "evidence.jsonl"), row)
    return row


def correct_evidence(d, eid, why, by, basis, **changes):
    """Append a row that corrects evidence row `eid`. basis = {"kind": words|data|undo, "refs" or "quote": ...}.
    There is no basis kind for a guess: a guess about the learner never changes their record."""
    if not basis or basis.get("kind") not in BASIS_KINDS:
        raise ValueError("a correction needs a basis: words (a quote), data (refs) or undo (refs)")
    if basis["kind"] == "words" and not basis.get("quote"):
        raise ValueError("basis words needs the learner's quote")
    if basis["kind"] in ("data", "undo") and not basis.get("refs"):
        raise ValueError("basis %s needs refs" % basis["kind"])
    old = {r["id"]: r for r in _read(os.path.join(d, "evidence.jsonl"))}.get(eid)
    if not old:
        raise KeyError(eid)
    row = dict(old)
    row.update(changes)
    if "result" in changes:
        row["score"] = RESULTS[changes["result"]]
    row.update({"id": new_id("e"), "at": now(), "corrects": eid, "why": why, "by": by, "basis": basis})
    _append(os.path.join(d, "evidence.jsonl"), row)
    return row


def _rows(d, raw=False):
    rows = _read(os.path.join(d, "evidence.jsonl"))
    if raw:
        return rows
    dead = {r["corrects"] for r in rows if r.get("corrects")}
    return [r for r in rows if r["id"] not in dead and not r.get("undo")]


def evidence(d, raw=False):
    return _rows(d, raw)


def predict(d, item, skill, p, session, cond=None, why=""):
    row = {"id": new_id("p"), "v": 1, "at": now(), "session": session, "item": item, "skill": skill,
           "p": round(float(p), 3), "cond": cond or {}, "why": why}
    _append(os.path.join(d, "predictions.jsonl"), row)
    return row


def set_estimate(d, item, skill, task, dir_, p, sure, why, evidence_ids=()):
    facet = "%s.%s" % (skill, task) + ("" if dir_ == "meaning" else ".form")
    row = {"v": 1, "at": now(), "item": item, "skill": skill, "task": task, "dir": dir_, "facet": facet,
           "p": round(p, 3), "sure": sure, "why": why, "evidence": list(evidence_ids)}
    _append(os.path.join(d, "estimates.jsonl"), row)
    items = _load(d, "items.json", {})
    it = items.setdefault(item, {"v": 1, "kind": item.split(":")[0], "form": item.split(":", 1)[1],
                                 "meta": {}, "weight": 1, "skills": {}, "notes": []})
    it["skills"][facet] = {"p": row["p"], "sure": sure, "at": row["at"]}
    _save(d, "items.json", items)
    return row


def set_item(d, item, **fields):
    items = _load(d, "items.json", {})
    it = items.setdefault(item, {"v": 1, "kind": item.split(":")[0], "form": item.split(":", 1)[1],
                                 "meta": {}, "weight": 1, "skills": {}, "notes": []})
    note = fields.pop("note", None)
    if note:
        it["notes"].append({"at": now(), "text": note})
    it.update(fields)
    _save(d, "items.json", items)
    return it


def pattern_add(d, text, test, evidence_ids=()):
    pats = _load(d, "patterns.json", [])
    pid = "P%d" % (len(pats) + 1)
    pats.append({"id": pid, "v": 1, "at": now(), "text": text, "test": test, "status": "open",
                 "evidence": list(evidence_ids), "log": []})
    _save(d, "patterns.json", pats)
    return pid


def pattern_set(d, pid, status, why):
    if status not in ("open", "holds", "fails", "retired"):
        raise ValueError(status)
    pats = _load(d, "patterns.json", [])
    for p in pats:
        if p["id"] == pid:
            p["log"].append({"at": now(), "from": p["status"], "to": status, "why": why})
            p["status"] = status
    _save(d, "patterns.json", pats)


def check(d, session):
    """Score this session's predictions against what happened (Brier; 0.25 is a coin toss)."""
    preds = {p["id"]: p for p in _read(os.path.join(d, "predictions.jsonl")) if p["session"] == session}
    tested, sq, surprises = 0, 0.0, []
    for r in _rows(d):
        p = preds.get(r.get("pred"))
        if not p or r["clean"].get("self_report"):
            continue
        tested += 1
        e = (p["p"] - r["score"]) ** 2
        sq += e
        if e >= 0.5:
            surprises.append({"item": r["item"], "p": p["p"], "got": r["result"]})
    return {"tested": tested, "brier": round(sq / tested, 3) if tested else None, "surprises": surprises[:20]}


def last_seen(d):
    out = {}
    for r in _rows(d):
        out[r["item"]] = r["at"]
    return out


def summary(d):
    rows = _rows(d)
    by = {}
    for r in rows:
        k = r["skill"] + "." + r["cond"].get("task", "recognize")
        s = by.setdefault(k, {"n": 0, "got": 0.0})
        s["n"] += 1
        s["got"] += r["score"]
    items = _load(d, "items.json", {})
    pats = _load(d, "patterns.json", [])
    return {"evidence": len(rows), "by_facet": by, "items": len(items),
            "patterns": [{"id": p["id"], "status": p["status"], "text": p["text"]} for p in pats]}


def word_history(d, item):
    return [r for r in _rows(d) if r["item"] == item]


def _load(d, name, default):
    p = os.path.join(d, name)
    if not os.path.exists(p):
        return default
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _save(d, name, obj):
    p = os.path.join(d, name)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Read a learner's picture")
    ap.add_argument("--task", required=True, choices=["summary", "check", "word"])
    ap.add_argument("--learner", default="main")
    ap.add_argument("--session")
    ap.add_argument("--item")
    a = ap.parse_args()
    # A pipe on Windows uses cp1252: escape what it can't show (\uXXXX stays valid JSON), don't crash.
    sys.stdout.reconfigure(errors="backslashreplace")
    dd = pdir(a.learner, "en")
    if a.task == "summary":
        print(json.dumps(summary(dd), ensure_ascii=False, indent=1))
    elif a.task == "check":
        print(json.dumps(check(dd, a.session), ensure_ascii=False, indent=1))
    else:
        print(json.dumps(word_history(dd, a.item), ensure_ascii=False, indent=1))
