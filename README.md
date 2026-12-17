# English tutor

The English twin of the Japanese tutor: the same local program, turned around for a learner whose
first language is Japanese. The screens and instructions are in Japanese; the content is English.
Where the Japanese tutor has a kanji panel, this one has an English word panel (sound, stress,
syllables, Japanese meaning, frequency band, look-alike sounds, your record).

It runs on the same PC beside the Japanese tutor, on its own port.

| Part | Port | Notes |
|---|---|---|
| English tutor server (`server.py`) | 7230 | Python standard library only. No packages to install. |
| Listener (speech to text) | 7221 or 7231 | Uses the Japanese tutor's listener on 7221 if it is running. Otherwise starts its own `hear.py` on 7231 the first time you record, with the Japanese tutor's `.venv-hear` Python (faster-whisper on the GPU). |
| English voice | — | Windows' built-in English voice (System.Speech), cached in `data/tts/`. If it can't run, the browser's English voice is used. |
| Local AI (Ollama) | 11434 | Only for 訳 (machine translation) in 読む. Optional. |

## Run it (PowerShell 5.1)

Clone it into the folder that holds `japanese-tutor`, so that `..\japanese-tutor\.venv-hear` is found:

```powershell
cd <the folder that holds japanese-tutor>
git clone https://github.com/2Trainz/english-tutor.git
cd english-tutor
```

Start it by double-clicking `Start English Tutor.cmd`, or by hand:

```powershell
cd <that folder>\english-tutor
& "..\japanese-tutor\.venv-hear\Scripts\python.exe" -I server.py
```

Then open http://127.0.0.1:7230/ in Chrome. Stop it with Ctrl+C in that window.

Any Python 3.9 or later works for the server; the `.venv-hear` one is used only because it is already
there. Don't run a bare `python` without a script: on Windows that can open the Store alias and hang.

Check it works (starts its own server on port 7239, plays a simulated learner through the first map,
then deletes that learner):

```powershell
& "..\japanese-tutor\.venv-hear\Scripts\python.exe" -I tools\check.py
```

### Settings (environment variables, all optional)

| Variable | Default | What it does |
|---|---|---|
| `ET_PORT` | 7230 | Server port |
| `ET_LEARNER` | main | Learner folder under `data\learners\` |
| `ET_HEAR_PY` | `..\japanese-tutor\.venv-hear\Scripts\python.exe` | Python used to start this program's own listener |
| `ET_WHISPER` / `ET_DEVICE` | large-v3-turbo / cuda | Model and device for this program's own listener |
| `ET_OLLAMA` / `ET_MODEL` | http://127.0.0.1:11434 / gemma4:12b | Local AI for 訳 |

Add `?dry=1` to a page address to try things without writing to the learner's real record, or
`?learner=name` to use another learner.

## What's in it

- **今日 (Today)**: runs the day. If the tutor chat (the cloud model) has written a lesson plan, its steps run
  in order with its aim and reasons shown; otherwise a fixed order runs: 聞いて言う, クイック質問, 思い出す,
  復習. A time dial (− 短く / + 長く) fits the day to the minutes you have. Each step can be ended early
  (it comes back next time) and has a ✎ メモ button for notes to the tutor. The program writes a return
  file per plan for the tutor chat to read. Plan format: `AGENT.md`.
  - **思い出す (Net)**: clues for one English word, English first, then mixed, then Japanese, then the first
    letter and its length. Say it (Space), or several words; N next clue, 1 warm, 2 cold, G tell me, T type.
    Then place it: 1 自分のもの, 2 見たことはある, 3 初めて. K if the listener misheard you, J if it didn't
    really come. 30 starter words in `content/en/net_cues.json`.
  - **クイック質問 (grammar)**: an English statement and a yes/no question, heard, not shown; the answer
    turns on the grammar (who did what, passive, tense, relative clauses…). → はい, ← いいえ, ↓ わからない,
    Space again. The answer screen shows the sentence, Japanese, the point and why, and word chips: click a
    word you didn't know and it goes to review. Only questions made of words you likely know are asked.
    Never negative questions (はい／いいえ work the other way). 45 questions in three levels.
  - **復習 (review)**: words you were told in Net, placed as new, or marked in quick questions. Hear it, 1 knew,
    2 didn't; a known word comes back later each time.
- **マップ (Map), `/probe`**: a measured sitting written as a *brief* by the cloud model. Each part has a
  format, the words to draw from, and what the model expects to happen and why. At the end the page
  shows the learner's edge (the frequency rank where they know about half), the expectations against
  what happened, a hear-vs-read comparison on the same words, and a review list. Formats: `word`
  (hear or read a word, pick the Japanese meaning), `pick-word` (Japanese cue, pick the English word),
  `pairs` (r/l, b/v, s/th, æ/ʌ… which did you hear), `spot` (hear a sentence, pick a meaning that was in
  it), `say` (see the Japanese, say the English word), `tell-meaning` (hear the English, say the meaning
  in Japanese). Keys: 1–4 choose, D don't know, R replay, P pause, Esc stop and keep, Space record, T type.
- **クイック質問 (Quick questions)**: a yes/no question by ear. → yes, ← no, ↓ don't know, Space replay.
- **聞いて言う (Hear and say)**: hear a sentence, say it back, and see which words the listener caught.
- **読む (Read)**: paste English; hover a word for the word panel; ▶ reads a sentence; 訳 asks the local AI
  for a translation, marked as machine-made.
- **単語 (Your words)**: every word with a record, by ear, eye and mouth.

The learner's record lives in `data\learners\<learner>\en\picture\`: an append-only evidence log,
the predictions made before each answer, and a check of how well they held (Brier score). See
`CORE.md` for how the record and the estimate work, and `AGENT.md` for how the cloud model writes
briefs and reads results.

## Checked, and not checked yet

Run end to end in the cloud (Linux) with a simulated learner and a scripted browser. On Windows
(Dec 13): `tools\check.py` passes, the server starts, `/api/health` finds the Japanese tutor's
listener on 7221, and the Windows voice returns a real wav.

Not run on Windows yet:

- recording from the microphone in Chrome and sending it to the listener
- an English answer from the shared listener on 7221 (it answers health; a recording hasn't been sent)
- starting this program's own `hear.py` on 7231
- `Start English Tutor.cmd`
- the pages in Chrome

The day runner (Dec 17: lesson plans, Net, grammar quick questions, review) has been run only in the
cloud: `tools\check.py` walks a plan through every step over HTTP, and a scripted browser runs a whole
day with typed answers. Not run anywhere yet: the day with a real microphone, Net answers through the
listener, and the Windows voice reading the grammar questions.

The Japanese meanings in the word bank come from a dictionary plus 387 hand fixes; they haven't been
checked by a native speaker. The same goes for the Japanese in the questions, sentences, Net clues and
grammar explanations.

## Not mirrored yet

The Japanese tutor has more than this. Not built here yet: Talk (conversation with the local AI and
fluency measures), story packs and graded texts, picture-book pages, lessons and gist reading, the
"Where am I?" check, recall from Japanese, the tray icon and backups, the whiteboard, the listener-check
items, and the four-step meaning ladder in the map's results. The core (record,
estimate, briefs) is built so these can be added on top.

## Licence

Code: this repository. Word bank: CC BY-SA 4.0, built from wordfreq, CMUdict and JMdict. See `SOURCES.md`.
