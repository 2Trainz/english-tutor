# Sources and licences

The program's own code is in this repository. The word bank `data/bank/en.json` is built by
`tools/build_bank_en.py` from three outside sources, and carries their licences:

| Source | What it gives | Licence |
|---|---|---|
| [wordfreq](https://github.com/rspeer/wordfreq) (Robyn Speer) | English word frequencies (the ranks and bands) | data CC BY-SA 4.0 |
| [CMU Pronouncing Dictionary](http://www.speech.cs.cmu.edu/cgi-bin/cmudict) | Pronunciations (ARPAbet, turned into IPA) and syllable counts | BSD-style |
| [JMdict](https://www.edrdg.org/jmdict/j_jmdict.html) (Electronic Dictionary Research and Development Group), via the `jamdict-data` 1.5 package | The Japanese cues: each English word's Japanese meaning, kana, and katakana-loanword flag | CC BY-SA 3.0 |

Because of the CC BY-SA sources, `data/bank/en.json` is shared under CC BY-SA 4.0 (compatible with
both). The hand fixes in `data/patches/bank_en.jsonl` are under the same terms.

`content/en/questions.json` and `content/en/sentences.json` were written for this program. Their
Japanese lines have not yet been checked by a native speaker (`native_checked: false`).
