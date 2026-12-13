# The core: record, estimate, briefs

This is the same design as the Japanese tutor's core, pointed at English.

## The record (`picture.py`)

Everything lives in `data/learners/<learner>/en/picture/` (or `picture/dry/` for `?dry=1`).

- `evidence.jsonl`: append-only. One row per answer: item (`w:<word>`), skill (`hear`, `read`, `say`,
  `write`), result (`got`, `partial`, `missed`), score, session, source tool, conditions (`cond`: task,
  direction, format, context, speed, voice, cold) and clean-up facts (`clean`: ms, replays, chance,
  dk, guessed, plus `x_` extras such as what the listener heard). A row is never edited. A correction
  is a new row that names its basis (`words`, `data` or `undo`).
- `predictions.jsonl`: before each map item is shown, the chance the learner gets it, with the reason.
  `check` scores these against the answers (Brier; 0.25 is a coin toss, lower is better).
- `estimates.json`, `items.json`, `patterns.json`: slower-moving conclusions, each with its evidence.

## The estimate (`bands.py`)

A learner's chance of knowing a word is modelled as a logistic curve over log frequency rank:
`p = 1 / (1 + exp(slope × (ln rank − ln edge)))`. The *edge* is the rank where they know about half.
Multiple-choice answers are corrected for chance. The fit is a grid search with a weak prior
(edge 800, slope 1.4); the range given is where the log-likelihood is within 1 of the best.
Katakana loanwords (`loan` tag) are kept out of the fit, because a Japanese speaker can often get
them from the katakana and they would make the edge look higher than it is.

Bands double: 1–250, 250–500, 500–1k, 1k–2k, 2k–4k, 4k–8k.

## The word bank (`data/bank/en.json`)

8,000 English words by frequency, each with IPA, syllables, a Japanese cue (the meaning shown to the
learner), other Japanese meanings, accepted Japanese answers for `tell-meaning`, part of speech, band,
*rivals* (other English words with the same Japanese cue, so they are never offered as the wrong
choices for each other) and *pinned* (no rival, so a `say` item has one right answer). Grammar words
are in the bank for the word panel but never asked. 378 minimal pairs over the contrasts Japanese
speakers find hard. Rebuild with `tools/build_bank_en.py`; hand fixes go in `data/patches/bank_en.jsonl`.

## Briefs and results (`probe.py`)

A brief (`*.brief.json`) is a planned sitting: title and note in Japanese, then parts. A part names
its `format`, where its words come from (`bands`, `words`, `same_as` another part, `pinned_only`,
`loans`), `minutes`, `max_items`, `rate`, `reveal`, and `expect` with a `why` for each number.
Briefs ship in `content/en/briefs/` and are copied into the learner's `probes/` folder the first time.
A brief is *pending* until `<id>.result.json` exists next to it.

Item picking: words near the current edge are weighted by p(1−p), with 20% picked at random across
the part's bands so the edge can move. The right answer stays on the server until the learner answers.

`say` and `tell-meaning` are judged from what the listener heard, which the learner sees and confirms
before it counts; they can type instead. A `say` answer is a match, a rival (another English word with
the same meaning), close (one or two letters off), other, or silent.
