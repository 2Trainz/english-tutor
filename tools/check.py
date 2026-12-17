"""Checks for the English tutor. Run from the repo folder:  python -I tools/check.py
Starts the server on a spare port, plays a simulated learner through the first map over HTTP,
and checks the bank, the judges and the estimate. Uses a throwaway learner (zz_check) and deletes it."""
import json, math, os, random, shutil, subprocess, sys, time, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import bands, day, probe  # noqa: E402

# A pipe on Windows uses the ANSI code page (cp1252), which has no Japanese: escape, don't crash.
sys.stdout.reconfigure(errors="backslashreplace")

PORT = 7239
L = "zz_check"
FAILS = []


def ok(cond, what):
    print(("PASS " if cond else "FAIL ") + what)
    if not cond:
        FAILS.append(what)


def call(path, body=None):
    url = "http://127.0.0.1:%d%s" % (PORT, path)
    if body is None:
        req = urllib.request.Request(url + ("&" if "?" in path else "?") + "learner=" + L)
    else:
        req = urllib.request.Request(url, data=json.dumps(dict(body, learner=L)).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        ct = r.headers.get("Content-Type", "")
        b = r.read()
        return json.loads(b) if "json" in ct else b


# --- bank ---
words, meta, pairs = bands.bank()
ok(meta["n"] >= 7000, "bank has %d words" % meta["n"])
for en, cue in [("water", "水"), ("dog", "犬"), ("eat", "食べる"), ("like", "好き"), ("go", "行く")]:
    w = words.get("w:" + en)
    ok(bool(w) and cue in [c["show"] for c in w["cues"]] + [w["cue"]["show"]],
       "cue for %s includes %s (got %s)" % (en, cue, w and w["cue"]["show"]))
ok(all(w.get("ipa") for w in words.values()), "every word has a sound (IPA)")
ok(len(pairs) >= 200, "%d sound pairs" % len(pairs))
ok(any(p["contrast"] == "r/l" for p in pairs), "r/l pairs present")

# --- judges ---
W = words["w:water"]
ok(probe.judge_say(W, "water") == "match", "say: 'water' matches water")
ok(probe.judge_say(W, "Water.") == "match", "say: punctuation and case ignored")
ok(probe.judge_say(W, "") == "silent", "say: silence is silent")
ok(probe.judge_say(W, "waiter") in ("close", "other"), "say: 'waiter' is not a match")
ok(probe.judge_meaning(W, "水") == "match", "meaning: 水 matches water")
ok(probe.judge_meaning(W, "みず") == "match", "meaning: みず matches water")
ok(probe.judge_meaning(W, "火") != "match", "meaning: 火 does not match water")

# --- estimate recovers a known edge ---
random.seed(7)
rows = []
ids = [w for w in words.values() if not w.get("skip") and "loan" not in w["tags"]]
for _ in range(300):
    w = random.choice(ids)
    p = 0.25 + 0.75 * bands.p_known(w["rank"], 1500, 1.4)
    rows.append({"item": w["id"], "score": 1.0 if random.random() < p else 0.0, "clean": {"chance": 0.25}})
est = bands.estimate(rows, meta)
ok(est["edge"] and 900 <= est["edge"] <= 2500, "estimate finds edge %s for true 1500 (range %s)" % (est["edge"], est["range"]))

# --- simulated learner over HTTP ---
# A Japanese adult with school English: reads to ~rank 2000, hears to ~700, says common words, r/l near chance.
EDGE = {"hear": 700, "read": 2000, "say": 500}
shutil.rmtree(os.path.join(ROOT, "data", "learners", L), ignore_errors=True)
env = dict(os.environ, ET_PORT=str(PORT), ET_LEARNER=L)
srv = subprocess.Popen([sys.executable, "-I", os.path.join(ROOT, "server.py")], cwd=ROOT, env=env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
try:
    for _ in range(40):
        try:
            h = call("/api/health")
            break
        except Exception:
            time.sleep(0.25)
    ok(h.get("ok"), "server answers on :%d" % PORT)
    ok(b"<html" in call("/"), "home page served")
    ok(b"<html" in call("/probe"), "map page served")
    ok(b"function speak" in call("/static/common.js"), "common.js served")
    b = call("/api/probe/briefs", {})
    ok(b["pending"] and b["pending"][0]["id"] == "first-map", "first map is waiting")
    brief = probe.load_brief("first-map", L)
    rng = random.Random(3)
    seen_fmt = {}
    for pi, part in enumerate(brief["parts"]):
        used = []
        while True:
            q = call("/api/probe/next", {"brief": "first-map", "part": pi, "used": used})
            if q.get("done"):
                break
            used.append(q["id"])
            seen_fmt[q["format"]] = seen_fmt.get(q["format"], 0) + 1
            skill = q["skill"]
            if q["format"] == "pairs":
                know = 0.5 if "r" in q.get("contrast", "") else 0.75
            else:
                know = bands.p_known(q["rank"], EDGE.get(skill, 1000), 1.4)
            body = {"qid": q["qid"], "ms": rng.randint(1500, 6000), "replays": 0, "voice": "browser"}
            if q["format"] == "say":
                w = words[q["id"]]
                body["typed"] = w["en"] if rng.random() < know else ""
            elif rng.random() < know:
                # the simulated learner knows it: find the right answer the way a person would
                w = words.get(q["id"])
                right = (w["en"] if q["format"] == "pick-word" else w["cue"]["show"]) if w else None
                body["choice"] = q["choices"].index(right) if right in q["choices"] else rng.randrange(len(q["choices"]))
            elif rng.random() < 0.6:
                body["dk"] = True
            else:
                body["choice"] = rng.randrange(len(q["choices"]))
            if q["format"] == "pairs" and "choice" not in body and not body.get("dk"):
                body["choice"] = 0
            r = call("/api/probe/answer", body)
            assert "result" in r, r
    ok(set(seen_fmt) == {"word", "pick-word", "pairs", "say"}, "all four parts ran: %s" % seen_fmt)
    res = call("/api/probe/end", {"brief": "first-map", "minutes": 20})
    for p in res["parts"]:
        print("     part %d %-9s n=%-3d got=%-5s dk=%-3d edge=%s range=%s" % (p["part"], p["format"], p["n"], p["got"], p["dk"], p["edge"], p["edge_range"]))
        for x in p["expect"]:
            print("       expect %s %.2f got %s -> %s" % (x["what"], x["expected"], x["got"], x["verdict"]))
    ok(res["items"] > 60, "%d answers recorded" % res["items"])
    ok(res["compare"] and res["compare"][0]["n"] > 10, "same words heard then read: %s" % res["compare"])
    # The simulated learner differs from the starting guess on purpose, so the score sits near a coin toss (0.25).
    ok(res["check"]["brier"] is not None and res["check"]["brier"] < 0.30, "predictions scored (Brier %s; 0.25 is a coin toss)" % res["check"]["brier"])
    pe = res["parts"][1]["edge"]
    he = res["parts"][0]["edge"]
    ok(he and pe and pe > he, "reading edge (%s) above hearing edge (%s), as simulated" % (pe, he))
    ok(os.path.exists(os.path.join(ROOT, "data", "learners", L, "en", "probes", "first-map.result.json")), "result file written")
    ok(not call("/api/probe/briefs", {})["pending"], "map no longer waiting after it ends")
    q = call("/api/qq/next", {"used": []})
    r = call("/api/qq/answer", {"id": q["id"], "answer": "yes", "ms": 2000})
    ok("right" in r, "quick question round trip")
    s = call("/api/sentences")["sentences"][0]
    r = call("/api/say_back", {"id": s["id"], "typed": s["en"]})
    ok(all(x["s"] == "said" for x in r["diff"]), "hear & say: perfect repeat is all green")
    t = call("/api/text", {"text": "The children went to the river. They were happy."})
    toks = [k for s in t["sentences"] for k in s["tokens"] if k["id"]]
    ok(any(k["t"] == "children" and k["id"] == "w:child" for k in toks), "reading: children -> child")
    ok(any(k["t"] == "went" and k["id"] == "w:go" for k in toks), "reading: went -> go")
    wp = call("/api/word?w=river")
    ok(wp["found"] and wp["ipa"], "word panel for river: %s %s" % (wp.get("ipa"), wp.get("cue")))
    ok(len(call("/api/words")["words"]) > 30, "your-words list filled")
    try:
        call("/api/state?learner=../x")
        ok(False, "bad learner name refused")
    except Exception:
        ok(True, "bad learner name refused")

    # --- the day: Today, a plan, Net, grammar quick questions, review ---
    t = call("/api/today", {"budget": 30})
    ok([b["id"] for b in t["blocks"]][:3] == ["warm", "ear", "net"], "today without a plan: %s" % [b["id"] for b in t["blocks"]])
    t = call("/api/today", {"budget": 6})
    ok(sum(b["minutes"] for b in t["blocks"]) <= 6.01 and t["dropped"], "the dial fits 6 minutes: %s, dropped %s" % ([(b["id"], b["minutes"]) for b in t["blocks"]], t["dropped"]))
    j = call("/api/net/judge", {"w": "w:weather", "typed": "climate, weather"})
    ok(j["verdict"] == "in_list", "net: weather in a list -> in_list")
    ok(call("/api/net/judge", {"w": "w:weather", "typed": "Weather."})["verdict"] == "hit", "net: weather alone -> hit")
    ok(call("/api/net/judge", {"w": "w:pray", "typed": "play"})["verdict"] == "near", "net: play for pray -> near (r/l)")
    ok(call("/api/net/judge", {"w": "w:rain", "typed": "あめ"})["japanese"], "net: Japanese answer noticed")
    ok(len(call("/api/net/judge", {"w": "w:rain", "typed": "x" * 30000})["heard"]) <= 200, "net: a long typed answer is cut to 200")
    pd = os.path.join(ROOT, "data", "learners", L, "en", "plans")
    os.makedirs(pd, exist_ok=True)
    with open(os.path.join(pd, "p1.plan.json"), "w", encoding="utf-8") as f:
        json.dump({"priority": "test", "steps": [{"tool": "net", "minutes": 4, "args": {"words": ["w:rain", "w:bird"]}},
                                                 {"tool": "ear", "minutes": 3}, {"tool": "nope"},
                                                 {"tool": "chat", "why": "talk"}]}, f)
    t = call("/api/today", {"budget": 30})
    ok(t.get("plan", {}).get("id") == "p1" and [b["id"] for b in t["blocks"]] == ["net", "ear", "chat"], "plan p1 drives today")
    ok([x["w"] for x in t["blocks"][0]["net"]] == ["w:rain", "w:bird"], "net words from the plan")
    ok([c["lang"] for c in t["blocks"][0]["net"][0]["cues"]][:3] == ["en", "en", "mix"], "net clues start in English")
    mk = lambda step, ph, **k: call("/api/day/mark", dict({"block": "x", "phase": ph, "plan": "p1", "step": step, "minutes": 1}, **k))
    mk(0, "start")
    ok(call("/api/net/save", {"w": "w:rain", "place": "1", "came": 0, "plan": "p1", "step": 0})["ok"], "net row saved")
    mk(0, "end")
    t = call("/api/today", {"budget": 30})
    ok(t["blocks"][0]["id"] == "net" and [x["w"] for x in t["blocks"][0]["net"]] == ["w:bird"], "net step stays open until every word is placed")
    call("/api/net/save", {"w": "w:bird", "place": "3", "told": True, "plan": "p1", "step": 0})
    mk(0, "end")
    ok(call("/api/today", {"budget": 30})["blocks"][0]["id"] == "ear", "net step done once all are placed")
    ok(any(x["w"] == "w:bird" for x in call("/api/review/due")["due"]), "a told word goes to review")
    try:
        call("/api/net/save", {"w": "w:bird", "place": "9"})
        ok(False, "net save without a place refused")
    except Exception:
        ok(True, "net save without a place refused")
    qp = call("/api/quick/plan", {"n": 8})
    ok(qp["level"] == 1 and len(qp["items"]) == 8 and all(i["level"] == 1 for i in qp["items"]), "quick: 8 level-1 grammar questions")
    ok(all(not i["question"].lower().startswith(("isn't", "aren't", "don't", "doesn't", "didn't")) for i in qp["items"]), "quick: no negative questions")
    ok(all(not w["base"] for i in qp["items"] for w in i["words"] if w["s"] in ("Ken", "Mary", "Tom", "Anna", "Lisa", "Mike", "Ben")), "quick: names get no word chip")
    rows = [{"q": i["id"], "ans": "yes" if i["a"] else "no", "ms": 2000} for i in qp["items"][:6]]
    call("/api/quick/save", {"rows": rows})
    ok(call("/api/quick/plan", {"n": 8})["level"] == 2, "quick: 6 of 6 right opens level 2")
    call("/api/quick/save", {"rows": [{"q": qp["items"][6]["id"], "ans": "idk", "unknown": ["car"]}]})
    ok(any(x["w"] == "w:car" for x in call("/api/review/due")["due"]), "quick: a word marked unknown goes to review")
    call("/api/day/mark", {"block": "ear", "phase": "start", "plan": "p1", "step": 1})
    call("/api/quick/save", {"rows": [{"q": qp["items"][7]["id"], "ans": "idk"}]})
    mk(1, "end")
    mk(3, "end")
    ok(call("/api/today", {"budget": 30})["blocks"][0]["id"] == "chat", "chat stays open until 'done in chat'")
    call("/api/note", {"text": "the r and l clue was hard", "plan": "p1", "step": 0, "block": "net"})
    mk(3, "end", chat_done=True)
    ret = open(os.path.join(pd, "p1.return.md"), encoding="utf-8").read()
    want = ["steps ended: 3 of 3", "rain: came at clue 0", "the r and l clue", "syntax: ", "unknown tool"]
    ok(all(x in ret for x in want), "return file for the tutor chat" + "".join(" (missing: %s)" % x for x in want if x not in ret))
    ok("plan" not in call("/api/today", {"budget": 30}), "a finished plan stops driving today")
    r = call("/api/review/save", {"w": "w:car", "ans": "knew", "ms": 3000})
    ok(r["ok"] and r["due"] > day.day_of(), "review: knew it -> due later (%s)" % r["due"])
    cc = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "check_content.py")], capture_output=True, text=True,
                        encoding="utf-8", errors="replace")
    ok(cc.returncode == 0, "Net clues and grammar questions pass their content check")
finally:
    srv.terminate()
    err = srv.stderr.read().decode("utf-8", "replace")
    if err.strip():
        print("server stderr:\n" + err[-2000:])
    if not os.environ.get("ET_KEEP"): shutil.rmtree(os.path.join(ROOT, "data", "learners", L), ignore_errors=True)

print("\n%d failed" % len(FAILS) if FAILS else "\nall passed")
sys.exit(1 if FAILS else 0)
