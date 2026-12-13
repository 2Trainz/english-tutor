"""Rank curves: how likely a learner knows a word, as a logistic over log(rank).

edge = the rank where p = 0.5; slope = how fast it falls off. Mirrors the Japanese tutor's bands.py.
"""
import json, math, os

ROOT = os.path.dirname(os.path.abspath(__file__))
PRIOR = {"edge": 800.0, "slope": 1.4}
EXPLORE = 0.2   # share of items picked from anywhere in the bands, not near the edge
CHANCE = 0.1    # floor: a learner can land a choice item without knowing it
_BANK = {}


def bank(lang="en"):
    if lang not in _BANK:
        with open(os.path.join(ROOT, "data", "bank", lang + ".json"), encoding="utf-8") as f:
            b = json.load(f)
        _BANK[lang] = b
    b = _BANK[lang]
    return b["words"], b["meta"], b.get("pairs", [])


def p_known(rank, edge, slope):
    x = slope * (math.log(max(rank, 1)) - math.log(max(edge, 1)))
    return 1.0 / (1.0 + math.exp(x))


def fit(rows, prior=None):
    """rows: [(rank, score 0..1)]. Grid search with a weak prior. Returns edge, slope, range (edge at +-1 log-lik)."""
    prior = prior or PRIOR
    if not rows:
        return {"edge": prior["edge"], "slope": prior["slope"], "range": [None, None], "n": 0}
    best, grid = None, []
    for e in [10 * 1.06 ** i for i in range(0, 130)]:
        for s in (0.6, 0.8, 1.0, 1.2, 1.4, 1.7, 2.0, 2.5, 3.0):
            ll = 0.0
            for rank, y in rows:
                p = CHANCE + (1 - CHANCE) * p_known(rank, e, s) if y is not None else 0.5
                p = min(max(p, 1e-4), 1 - 1e-4)
                ll += y * math.log(p) + (1 - y) * math.log(1 - p)
            # weak prior on edge (log-normal) and slope
            ll -= 0.5 * ((math.log(e) - math.log(prior["edge"])) / 2.0) ** 2
            ll -= 0.5 * ((s - prior["slope"]) / 1.0) ** 2
            grid.append((ll, e, s))
            if best is None or ll > best[0]:
                best = (ll, e, s)
    ok = [e for ll, e, s in grid if ll >= best[0] - 1.0]
    return {"edge": round(best[1]), "slope": best[2], "range": [round(min(ok)), round(max(ok))], "n": len(rows)}


def band_of(rank, meta):
    for i, b in enumerate(meta["bands"]):
        if b["from"] <= rank < b["to"] or (i == len(meta["bands"]) - 1 and rank >= b["from"]):
            return i
    return len(meta["bands"]) - 1


def estimate(rows, meta):
    """rows: evidence rows that carry x_rank in clean or a bank item. Returns per-band counts and a fit."""
    words, _, _ = bank("en")
    pts, bands = [], {}
    for r in rows:
        w = words.get(r["item"])
        if not w or "loan" in w.get("tags", []):
            continue
        pts.append((w["rank"], r["score"]))
        b = band_of(w["rank"], meta)
        s = bands.setdefault(b, {"band": b, "n": 0, "known": 0.0})
        s["n"] += 1
        s["known"] += r["score"]
    out = fit(pts)
    out["bands"] = [bands[k] for k in sorted(bands)]
    return out
