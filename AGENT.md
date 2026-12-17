# For the cloud model: writing briefs and reading results

You are the teacher. The program measures; you decide what to measure next and what it means.

## Before writing a brief

Read the learner's record: `python -I picture.py --task summary --learner main`, the last
`probes/*.result.json`, and `events.jsonl`. Know the current hearing and reading edges and how sure
they are (the range). Don't plan from old notes alone.

## Writing a brief

- Title and note in Japanese, plain and short. Tell the learner what the sitting is for and that
  "わからない" (D) is better than a guess.
- Keep a sitting near 20–25 minutes in all. Put the easiest-to-start part first.
- Every part gets `expect` numbers with a `why` for each, written in Japanese because the learner
  reads them on the results screen. Write what you actually expect, from the record, so the result
  can prove you wrong. If you have no basis, say so in the `why`.
- Use `same_as` to put the same words through two skills (hear, then read) when the gap between them
  is the question.
- Use `pairs` only for the contrasts you want to measure; `bands` narrows them by frequency.
- `say` items should use `pinned_only: true` unless you want rivals to count.
- Save it as `data/learners/<learner>/en/probes/<id>.brief.json`. It shows on 今日 at once.

## Reading a result

`<id>.result.json` has per part: n, got, dk, edge with its range, expectation verdicts (held, higher,
lower), the hear-vs-read comparison for `same_as` parts, the review list (with what the listener heard
for spoken answers) and the prediction check (Brier, surprises).

- Trust an edge only as far as its range. 28 items gives a wide range; say so.
- A surprise (a prediction ≥0.7 that missed, or ≤0.3 that landed) is worth a look: was it the word,
  the cue, the voice, or the listener?
- If the learner says the listener misheard them, that answer is marked `self_report` and left out of
  the check. Don't argue with it.
- Write what you conclude as a pattern or estimate with its evidence, not as a fact.

## The day: writing a lesson plan

The 今日 screen runs a plan you write; with no plan it runs a fixed order (hear & say, quick
questions, Net, review). Before writing one, read the last returns:
`data/learners/<learner>/en/plans/*.return.md` (the learner's own notes come first in each).

Save a plan as `data/learners/<learner>/en/plans/<YYYY-MM-DD><letter>.plan.json`. Plans run in
filename order; the first one with an unfinished step is the active one. Set `"retired": true` to
drop one. An example is in `content/en/plans/example.plan.json`.

```json
{"priority": "shown as 今日のねらい (Japanese)", "why": "for you, echoed in the return",
 "steps": [{"tool": "warm|ear|net|review|map|chat", "title": "optional", "minutes": 6,
            "why": "shown under the step title (Japanese)", "args": {}}]}
```

| tool | what it is | args | done when |
|---|---|---|---|
| warm | 聞いて言う: hear a sentence, say it back | `n`, `sentences[{id,en,ja}]`, `hearings` | ended |
| ear | クイック質問: grammar yes/no by ear | — (count follows minutes) | ended |
| net | 思い出す: say the English word the clues point to | `words` (≤40 ids like `w:rain`), `cues` {id: [...]}, `angles` | every word placed |
| review | 復習: hear a due word, check yourself | — | 80% of its minutes, or nothing due |
| map | a map brief | `brief` | the brief's result exists |
| chat | happens in the chat with you | — | the learner presses チャットで完了 |

The program writes `<id>.result.json` and `<id>.return.md` beside the plan. A step cut short comes
back next time. Unknown tools are skipped, never blocking.

**Net clues** live in `content/en/net_cues.json`, or in a step's `args.cues`. Each word gets clues at
three distances: English (`said`: a plain description; `frame`: a sentence with ___), a `mix` line
(English with one Japanese word), then Japanese (`scene`, `edges`). They show in that order, then the
first letter, then the length. A clue never contains the word or its forms. Keep English clue words
common. Run `python -I tools/check_content.py` after writing clues.

**Grammar quick questions** live in `content/en/syntax_questions.json`: an English statement, then a
yes/no question whose answer turns on the grammar, not on world knowledge. Never a negative or tag
question (はい to 「〜ないですか」 means English "No"). `point`, `ja` and `why` are Japanese. A
question is asked only when every content word is one the learner likely knows by ear: in the
learner's record as known, a katakana loan, within the common rank (2000 until the hearing curve has
8 answers), in `new`, or heard in both halves. Levels open when 5 of the last 6 at the level below were
right.
