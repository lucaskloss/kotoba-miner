# Vocabulary level data

These are approximate study lists, not official JLPT or CEFR word assignments. Both adapted TSV datasets in this directory are distributed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). This notice concerns level data, not the app code.

## Japanese — `jlpt.tsv`

Contains data from [OpenJLPT](https://github.com/evanclan/OpenJLPT/tree/0d1d3410bec90bd4098a7c72de820543cb4f707c) (CC BY-SA 4.0), which uses JMdict and KANJIDIC2 (EDRDG), [Jonathan Waller's JLPT lists](https://www.tanos.co.uk/jlpt/), and Tatoeba. See [upstream attribution](https://github.com/evanclan/OpenJLPT/blob/0d1d3410bec90bd4098a7c72de820543cb4f707c/NOTICE.md) and [EDRDG licence](https://www.edrdg.org/edrdg/licence.html).

From `data/csv/vocab-n5.csv` through `vocab-n1.csv` (7,811 source entries), retained only spelling, reading and level. Expanded semicolon-separated alternate spellings with the source reading, deduplicated spelling/reading pairs in easiest-first order and sorted the rows. No example sentences or translations are included. The app normalizes kana in readings but does not assume homographs have the same level.

## German — `cefr-de.tsv`

Adapted from [ph98/german-cefr-wordlist](https://github.com/ph98/german-cefr-wordlist/tree/d76fe124fccd17c2827737c1ddec9fcfe6c43e92) (`data/german_cefr_wordlist.json`; [source MIT notice](LICENSE-de.txt)). Based on [FrequencyWords](https://github.com/hermitdave/FrequencyWords) by Hermit Dave, © 2016, using OpenSubtitles data. FrequencyWords content is [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

Retained lowercase spelling and level only, omitted entries classified `X`, and sorted by spelling. The 11,382 labels are model-assisted estimates based on subtitle frequencies. The list mixes lemmas and surface forms; we match the mined headword, not an arbitrary inflection. German homographs differing only in case share a label. Coverage is uneven, particularly C2 (80 entries). No level is inferred for missing words.
