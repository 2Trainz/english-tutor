"""Checks the hand-written day content: Net clues and grammar quick questions.

    python -I tools/check_content.py

Net clues: every word has clues in English, a mix, and Japanese; no clue contains the word or its forms;
English clue words that may be hard (rank past 3000) are listed. Quick questions: a statement then a yes/no
question, no negative or tag question, the Japanese lines are there, and which words a learner with no
record yet could stumble on.
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.stdout.reconfigure(errors="backslashreplace")
import bands, day, server  # noqa: E402

WANT = {"en": 2, "mix": 1, "ja": 2}
TAG_Q = re.compile(r",\s*(isn't|aren't|don't|doesn't|didn't|won't|can't|is|are|do|does|did|will|can)\s+\w+\s*\?$", re.I)


def net():
    words, _, _ = bands.bank()
    bad = 0
    for wid, v in day.net_cues().items():
        w = words.get(wid)
        if not w:
            print("NET  %s: not in the bank" % wid); bad += 1; continue
        n = {}
        for c in v["cues"]:
            n[c["lang"]] = n.get(c["lang"], 0) + 1
            toks = [t.lower() for t in re.findall(r"[A-Za-z]+", c["text"])]
            if set(toks) & day._forms(w["en"]):
                print("NET  %s: clue says the word: %s" % (w["en"], c["text"])); bad += 1
            if c["lang"] in ("en", "mix"):
                hard = [t for t in toks if (server.lemma(t) and words[server.lemma(t)]["rank"] > 3000)]
                if hard:
                    print("note %s: harder clue words %s" % (w["en"], ", ".join(sorted(set(hard)))))
        for k, m in WANT.items():
            if n.get(k, 0) < m:
                print("NET  %s: wants %d %s clue(s), has %d" % (w["en"], m, k, n.get(k, 0))); bad += 1
    return bad


def quick():
    bad = 0
    item_ids = set()
    for q in day.quick_bank()["questions"]:
        if q["id"] in item_ids:
            print("QQ   %s: id used twice" % q["id"]); bad += 1
        item_ids.add(q["id"])
        st, qn = day.split_q(q["q"])
        if not qn:
            print("QQ   %s: needs a statement, then a question" % q["id"]); bad += 1; continue
        if day.NEG_Q.search(qn) or TAG_Q.search(qn):
            print("QQ   %s: negative or tag question: %s" % (q["id"], qn)); bad += 1
        for k in ("ja", "why", "point"):
            if not q.get(k):
                print("QQ   %s: no %s" % (q["id"], k)); bad += 1
        if q.get("level") not in (1, 2, 3) or not isinstance(q.get("a"), bool):
            print("QQ   %s: level 1-3 and a true/false" % q["id"]); bad += 1
        unk = day.quick_unknown("__check__", q, server.lemma, 2000, (set(), set()))
        if unk:
            print("note %s: a new learner may not know %s" % (q["id"], ", ".join(unk)))
    return bad


if __name__ == "__main__":
    b = net() + quick()
    print("problems: %d" % b)
    sys.exit(1 if b else 0)
