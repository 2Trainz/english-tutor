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
