"""Build the English word bank (data/bank/en.json) for Japanese-speaking learners.

Runs where its sources are available (it was run in the cloud; the bank ships built).
Sources:
  - wordfreq (Speer et al., data CC BY-SA 4.0): English word frequency -> rank
  - CMU Pronouncing Dictionary via the `cmudict` package (BSD): sounds, stress, syllables
  - JMdict (EDRDG, CC BY-SA 3.0/4.0) read from jamdict-data's jamdict.db: Japanese cue for each word
Usage: python -I tools/build_bank_en.py <path to jamdict.db> [out_dir]
"""
import json, re, sqlite3, sys, os, time, collections

ARPA = {"AA": "ɑ", "AE": "æ", "AH": "ʌ", "AO": "ɔ", "AW": "aʊ", "AY": "aɪ", "B": "b", "CH": "tʃ", "D": "d",
        "DH": "ð", "EH": "ɛ", "ER": "ɝ", "EY": "eɪ", "F": "f", "G": "ɡ", "HH": "h", "IH": "ɪ", "IY": "i",
        "JH": "dʒ", "K": "k", "L": "l", "M": "m", "N": "n", "NG": "ŋ", "OW": "oʊ", "OY": "ɔɪ", "P": "p",
        "R": "ɹ", "S": "s", "SH": "ʃ", "T": "t", "TH": "θ", "UH": "ʊ", "UW": "u", "V": "v", "W": "w",
        "Y": "j", "Z": "z", "ZH": "ʒ"}
VOWELS = {"AA", "AE", "AH", "AO", "AW", "AY", "EH", "ER", "EY", "IH", "IY", "OW", "OY", "UH", "UW"}
# Sound contrasts that Japanese speakers commonly find hard (minimal pairs are built from these).
CONTRASTS = [("R", "L", "r/l"), ("B", "V", "b/v"), ("S", "TH", "s/th"), ("Z", "DH", "z/th"),
             ("F", "HH", "f/h"), ("AE", "AH", "æ/ʌ"), ("IY", "IH", "i/ɪ"), ("UW", "UH", "u/ʊ"),
             ("AA", "AH", "ɑ/ʌ"), ("S", "SH", "s/sh"), ("ER", "AA", "er/ar")]
BANDS = [(1, 250), (250, 500), (500, 1000), (1000, 2000), (2000, 4000), (4000, 8000)]
PRI = {"news1": 3, "ichi1": 3, "spec1": 3, "gai1": 3, "news2": 1, "spec2": 1, "ichi2": 1, "gai2": 1}
KATA = re.compile(r"^[゠-ヿー・]+$")
# Grammar words: kept in the bank for the word panel, but never probed (a Japanese cue can't stand for them).
FUNCTION = set("""a an the to of and or nor in on at by for from with without into onto upon about above below
over under after before since until till than as but if though although because while whereas so yet not no
is am are was were be been being do does did done have has had having will would shall should can could may
might must i me my mine you your yours he him his she her hers it its we us our ours they them their theirs
this that these those there here what which who whom whose when where why how all any each every some such
both either neither other another one ones s t don didn doesn isn wasn aren weren ll ve re d m o oh ok okay
yes yeah hey hi um uh just also too very really then than""".split())


ONSETS = {("S", x) for x in "P T K M N L W F".split()} | {(x, y) for x in "P B K G F" .split() for y in ("L", "R")} \
    | {(x, "R") for x in ("T", "D", "TH", "SH")} | {(x, "W") for x in ("T", "D", "K", "G", "S")} \
    | {(x, "Y") for x in ("P", "B", "K", "F", "M", "V", "HH")} \
    | {("S", "P", "R"), ("S", "P", "L"), ("S", "T", "R"), ("S", "K", "R"), ("S", "K", "W")}


def ipa(phones):
    """ARPAbet -> IPA. Stress marks go before the syllable's onset, as dictionaries print them;
    a one-syllable word gets no mark."""
    bases = [p.rstrip("012") for p in phones]
    nv = sum(1 for b in bases if b in VOWELS)
    marks = {}
    for i, p in enumerate(phones):
        if bases[i] in VOWELS and p[-1] in "12" and nv > 1:
            j = i
            while j > 0 and bases[j - 1] not in VOWELS and bases[j - 1] != "NG":
                cl = tuple(bases[j - 1:i])
                if len(cl) > 1 and cl not in ONSETS:
                    break
                j -= 1
            marks[j] = "ˈ" if p[-1] == "1" else "ˌ"
    out = []
    for i, p in enumerate(phones):
        s = ARPA.get(bases[i], bases[i].lower())
        if bases[i] == "AH" and p.endswith("0"):
            s = "ə"
        out.append(marks.get(i, "") + s)
    return "".join(out)


def norm_gloss(g):
    g = re.sub(r"\([^)]*\)", " ", g)
    g = re.sub(r"\s+", " ", g).strip()
    verb = False
    if g.startswith("to "):
        g, verb = g[3:], True
    return g, verb


def pos_kind(posl):
    t = " ".join(posl).lower()
    if "verb" in t and "adverb" not in t and "auxiliary" not in t:
        return "verb"
    if "adjective" in t or "adjectival" in t or "prenominal" in t:
        return "adj"
    if "adverb" in t:
        return "adv"
    if "noun" in t or "pronoun" in t:
        return "noun"
    if "expression" in t:
        return "expr"
    if "interjection" in t:
        return "intj"
    return "other"


def load_jmdict(db):
    c = sqlite3.connect(db)
    kanji = collections.defaultdict(list)
    for kid, idseq, text in c.execute("select ID,idseq,text from Kanji"):
        kanji[idseq].append((kid, text))
    kana = collections.defaultdict(list)
    for kid, idseq, text in c.execute("select ID,idseq,text from Kana"):
        kana[idseq].append((kid, text))
    kjp = collections.defaultdict(list)
    for kid, t in c.execute("select kid,text from KJP"):
        kjp[kid].append(t)
    knp = collections.defaultdict(list)
    for kid, t in c.execute("select kid,text from KNP"):
        knp[kid].append(t)
    senses = collections.defaultdict(list)
    for sid, idseq in c.execute("select ID,idseq from Sense order by ID"):
        senses[idseq].append(sid)
    gloss = collections.defaultdict(list)
    for sid, text in c.execute("select sid,text from SenseGloss"):
        gloss[sid].append(text)
    pos = collections.defaultdict(list)
    for sid, t in c.execute("select sid,text from pos"):
        pos[sid].append(t)
    misc = collections.defaultdict(list)
    for sid, t in c.execute("select sid,text from misc"):
        misc[sid].append(t)
    entries = {}
    for idseq in senses:
        ks, ns = kanji.get(idseq, []), kana.get(idseq, [])
        if not ns:
            continue

        def score(tags):
            s = sum(PRI.get(t, 0) for t in tags)
            nf = [int(t[2:]) for t in tags if t.startswith("nf")]
            if nf:
                s += max(0, 3 - min(nf) // 12)
            return s
        kscore = [(score(kjp[k]), t) for k, t in ks]
        nscore = [(score(knp[k]), t) for k, t in ns]
        best_k = max(kscore)[1] if kscore else None
        best_n = max(nscore)[1]
        if kscore and max(kscore)[0] < max(nscore)[0]:
            best_k = None  # the kana form is the common one
        common = max([s for s, _ in kscore] + [s for s, _ in nscore])
        lastpos = []
        sl = []
        for sid in senses[idseq]:
            p = pos.get(sid) or lastpos
            lastpos = p
            sl.append({"g": gloss.get(sid, []), "pos": p, "misc": misc.get(sid, [])})
        if sl and "word usually written using kana alone" in sl[0]["misc"]:
            best_k = None
        gai = any("gai1" in knp[k] or "gai2" in knp[k] for k, _ in ns)
        entries[idseq] = {"gai": gai, "kanji": best_k, "kana": best_n, "forms": [t for _, t in ks] + [t for _, t in ns],
                          "common": common, "senses": sl}
    return entries


def main():
    db = sys.argv[1]
    out_dir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(__file__), "..", "data", "bank")
    import wordfreq, cmudict
    cmu = cmudict.dict()
    t0 = time.time()
    entries = load_jmdict(db)
    import math
    jfreq = wordfreq.get_frequency_dict("ja")

    def jz(e):
        return max(math.log10(jfreq.get(f, 1e-9)) + 9 for f in [e["kanji"] or e["kana"], e["kana"]])
    print("jmdict entries", len(entries), round(time.time() - t0, 1), "s")
    # reverse index: english word -> candidate cues
    rev = collections.defaultdict(list)
    for idseq, e in entries.items():
        if e["common"] <= 0:
            continue
        for si, s in enumerate(e["senses"]):
            if any(m in ("archaism", "obsolete term", "rare term", "vulgar expression or word", "obscure term")
                   for m in s["misc"]):
                continue
            for gi, g in enumerate(s["g"]):
                if g[:1].isupper() and not g.startswith("I "):
                    continue  # proper nouns
                w, verb = norm_gloss(g)
                if not re.fullmatch(r"[a-z][a-z'\-]*", w):
                    continue
                rev[w].append((idseq, si, gi, verb, s["pos"]))
    words = []
    seen = set()
    kept = set()
    for w in wordfreq.top_n_list("en", 40000):
        if w in seen or not re.fullmatch(r"[a-z]+", w):
            continue
        seen.add(w)
        if len(w) == 1 and w not in ("a", "i"):
            continue
        if w not in rev or w not in cmu:
            continue
        stem = None
        for suf, add in (("ies", "y"), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"), ("d", ""), ("ing", ""), ("ing", "e")):
            if w.endswith(suf) and len(w) - len(suf) >= 2:
                st = w[: len(w) - len(suf)] + add
                if st in kept:
                    stem = st
                    break
        if stem:
            ids_w = {c[0] for c in rev[w]}
            ids_s = {c[0] for c in rev[stem]}
            if ids_w & ids_s:
                continue  # an inflected form of a word already in the bank
        cands = []
        for idseq, si, gi, verb, posl in rev[w]:
            e = entries[idseq]
            show = e["kanji"] or e["kana"]
            if re.search(r"[Ａ-Ｚａ-ｚ]", show):
                continue
            kata = KATA.match(e["kana"]) is not None and not e["kanji"]
            sc = jz(e) * 1.5 + e["common"] - si * 2.5 - gi * 1.5 - (2 if kata else 0) + (2 if si == 0 and gi == 0 else 0)
            cands.append((sc, idseq, si, verb, posl, show, kata))
        if not cands:
            continue
        cands.sort(key=lambda x: -x[0])
        best = cands[0]
        native = [c for c in cands if not c[6]]
        loan = any(c[6] and c[2] == 0 and entries[c[1]]["gai"] for c in cands)
        cue = native[0] if native and native[0][0] >= best[0] - 4 else best
        e = entries[cue[1]]
        kind = pos_kind(cue[4])
        alts, alt_forms = [], set()
        for c in cands:
            ee = entries[c[1]]
            f = ee["kanji"] or ee["kana"]
            if f in alt_forms:
                continue
            alt_forms.add(f)
            alts.append({"show": f, "kana": ee["kana"]})
        accept = sorted({f for c in cands[:8] for f in entries[c[1]]["forms"]})
        phones = cmu[w][0]
        senses = []
        for s in e["senses"][:3]:
            senses.append("; ".join(s["g"][:4]))
        words.append({"en": w, "zipf": round(wordfreq.zipf_frequency(w, "en"), 2), "pos": kind,
                      "cue": {"show": e["kanji"] or e["kana"], "kana": e["kana"]},
                      "cues": alts[:5], "accept": accept[:40], "senses_en": senses,
                      "arpa": " ".join(phones), "ipa": ipa(phones),
                      "syll": sum(1 for p in phones if p.rstrip("012") in VOWELS),
                      "tags": (["loan"] if loan else []) + (["function"] if w in FUNCTION else []),
                      "skip": w in FUNCTION, "verb_gloss": cue[3]})
        kept.add(w)
        if len(words) >= 8000:
            break
    # patches: hand fixes to cues, kept apart from the sources (data/patches/bank_en.jsonl)
    ppath = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "patches", "bank_en.jsonl")
    applied = unused = 0
    if os.path.exists(ppath):
        byw = {r["en"]: r for r in words}
        for line in open(ppath, encoding="utf-8"):
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            pt = json.loads(line)
            r = byw.get(pt["en"])
            if not r:
                unused += 1
                continue
            if "cue" in pt:
                show, kana = pt["cue"]
                r["cue"] = {"show": show, "kana": kana}
                if all(c["show"] != show for c in r["cues"]):
                    r["cues"].insert(0, {"show": show, "kana": kana})
                for f in (show, kana):
                    if f not in r["accept"]:
                        r["accept"].append(f)
            for k in ("pos", "skip"):
                if k in pt:
                    r[k] = pt[k]
            if "accept" in pt:
                r["accept"] = sorted(set(r["accept"]) | set(pt["accept"]))
            r.setdefault("patched", []).append(pt.get("id", "?"))
            applied += 1
    print("patches applied", applied, "unused", unused)
    # ranks, ids, rivals
    by_cue = collections.defaultdict(list)
    out = {}
    for i, r in enumerate(words, 1):
        r["rank"] = i
        r["id"] = "w:" + r["en"]
        by_cue[r["cue"]["show"]].append(r["en"])
    for r in words:
        riv = [x for x in by_cue[r["cue"]["show"]] if x != r["en"]]
        r["rivals"] = riv[:6]
        r["pinned"] = not riv
        out[r["id"]] = r
    # minimal pairs among the first 8000
    pron = {r["en"]: tuple(p.rstrip("012") for p in r["arpa"].split()) for r in words}
    index = collections.defaultdict(list)
    for w, ph in pron.items():
        for i in range(len(ph)):
            index[ph[:i] + ("*",) + ph[i + 1:]].append((w, ph[i]))
    pairs, seenp = [], set()
    for key, lst in index.items():
        for a, pa in lst:
            for b, pb in lst:
                if a >= b:
                    continue
                for x, y, label in CONTRASTS:
                    if {pa, pb} == {x, y}:
                        k = (a, b)
                        if k in seenp:
                            continue
                        seenp.add(k)
                        ra, rb = out["w:" + a]["rank"], out["w:" + b]["rank"]
                        pairs.append({"id": "s:%s|%s" % (a, b), "a": a, "b": b, "contrast": label,
                                      "rank": max(ra, rb)})
    pairs.sort(key=lambda p: p["rank"])
    meta = {"lang": "en", "learner_l1": "ja", "bands": [{"from": a, "to": b} for a, b in BANDS],
            "built": time.strftime("%Y-%m-%dT%H:%M:%S"), "n": len(out), "pairs": len(pairs),
            "sources": ["wordfreq (CC BY-SA 4.0)", "CMU Pronouncing Dictionary (BSD)",
                        "JMdict, EDRDG (CC BY-SA), via jamdict-data 1.5"]}
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "en.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"meta": meta, "words": out, "pairs": pairs}, f, ensure_ascii=False, separators=(",", ":"))
    print("words", len(out), "pairs", len(pairs), "loan", sum("loan" in r["tags"] for r in words))


if __name__ == "__main__":
    main()
