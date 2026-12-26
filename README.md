![Hon Miner — Mine vocabulary from books and subtitles into Anki decks](social-preview.png)

# Hon Miner — Japanese and German vocabulary to Anki

Mine unfamiliar words from EPUB, SRT or TXT files. Each card shows the dictionary form and highlights the word **in its first sentence**, even if a later example is shorter. The answer includes local dictionary definitions, a Japanese reading where available, source location, occurrence count and dictionary credit. No accounts, online translation or Anki connection required.

## Start on macOS

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) (for example, `brew install uv`), open Terminal in this folder and run:

```bash
uv run app.py
```

Or double-click `start.command` in Finder. `uv` manages Python (3.10–3.14), `.venv` and the dependencies in `pyproject.toml` and `uv.lock`. The first run needs internet access to install missing dependencies, including the German spaCy model from the official spaCy GitHub releases. `uv sync --locked` can install these ahead of time. No separate model download command, frontend build or server is needed. Text analysis runs locally.

The app picks an available local port, prints the URL (for example, `http://127.0.0.1:54321`), and opens it in your browser. Select Japanese or German and click **Try a sample** to run the full extraction, or paste your own sentences and click **Extract vocabulary**. If no dictionary is enabled, follow the instructions below. Click a word in the results to preview the card. Use the server URL, not `index.html` directly.

Leave Terminal open while testing. Press Ctrl+C to stop. Use `uv run app.py --no-browser --port 8766` for a different port without launching a browser. This server is for private localhost use only.

## Dictionaries

Select the **source language** of your book or subtitles. The active dictionaries are listed beside it. If they’re already installed, skip straight to mining. On a new installation, expand **Manage dictionaries**, download a dictionary below, then **Import dictionary**. Leave ZIPs compressed. Indexing can take a few minutes. All lookups are offline after installation.

| Source | Recommended dictionary | Other options |
| --- | --- | --- |
| Japanese | [JMdict → English (Yomitan ZIP)](https://github.com/yomidevs/jmdict-yomitan/releases/latest/download/JMdict_english.zip) | [Other JMdict ZIPs](https://github.com/yomidevs/jmdict-yomitan/releases/latest) or [classic multilingual JMdict.gz](https://ftp.edrdg.org/pub/Nihongo/JMdict.gz) / uncompressed classic XML |
| German | [Wiktionary → English (Yomitan ZIP)](https://huggingface.co/datasets/daxida/wty-release/resolve/main/latest/dict/de/en/wty-de-en.zip) | [Wiktionary-to-Yomitan downloads](https://yomidevs.github.io/wiktionary-to-yomitan/download/) — select German as the source and choose a **Main** dictionary |

- Import multiple Yomitan **format 3 term dictionaries** (`index.json` and `term_bank_*.json` in the ZIP root). The ZIP’s `targetLanguage` determines the definition language. For ZIPs that omit it, set the dropdown before importing. If `sourceLanguage` is missing, check the source yourself. Classic JMdict is Japanese-only and reads its language labels from the XML.
- Enable, disable or remove individual dictionaries. Reimporting the same title and language pair updates the index. Classic JMdict continues to use `data/jmdict.sqlite`. Other indexes live alongside it in `data/`. Re-extract after changing dictionaries to refresh existing results. Removing a dictionary deletes its local index, not the original download or exported cards.
- Structured glosses are converted to plain text. This is not a full Yomitan renderer: media, styling, frequency, pitch, kanji-only and IPA-only dictionaries are not supported. Upload limit: 100 MB per request; ZIP term banks are limited to 100 MB each and 1 GB total when unpacked.

## Make a deck

1. Select **Japanese** and try `examples/sample.txt`, or select **German** and try `examples/german.srt`. In the latter, `gingen` and `geht` should produce one `gehen` card with two occurrences and the first cue, `Die Kinder gingen nach Hause.`
2. Choose the **definition languages** to include. These are independent of the source language. The **Dictionary** tab searches enabled dictionaries without mining a file.
3. Optionally paste known dictionary forms (one per line), or import a UTF-8 Anki **Notes in Plain Text** export with the word as the first field. `人気|ひとけ` excludes just that reading. German known-word filtering ignores case. The two lists are saved separately in this browser, not synced with Anki.
4. Under **Word types to extract**, choose nouns, verbs, adjectives and/or adverbs (all four are on by default). German word types come from the sentence, so dictionaries without grammatical labels work automatically. Select a minimum occurrence count and click **Extract vocabulary**. Re-extract after changing filters. The count uses the entire file, but the example and its location stay fixed at the first match. Search, sort and select the words to export. Click a word to preview the card, edit glosses or mark it known. Review edits are temporary; export before changing languages or closing the page.
5. Name your deck, **Export APKG** and open it in Anki. Japanese and German have separate note types and stable identifiers. Existing Japanese IDs are preserved. Reimport behavior depends on Anki’s merge settings. For TSV, map the eight fields (Word, Reading, Definition, Sentence, Part of speech, Source, Occurrences, Dictionary) and enable HTML.

## Filter by vocabulary level

After extraction, use **JLPT level** (Japanese N5 → N1) or **CEFR level** (German A1 → C2) in **Vocabulary review**. Choose **N2** or **C1** for that exact band, not that level and above. Each option shows its word count. The level appears under each headword; frequency still counts occurrences in your input.

The level filter limits **both review and APKG/TSV export**. Switching levels keeps your edits and checkboxes. Choose **All levels** to return to the full list. Search only narrows the displayed results; **Select results** and **Deselect results** affect matching rows. The selected card count is the number that will be exported.

Both lists are included offline. They are **estimates**, not official exam lists. Japanese uses OpenJLPT spelling/reading pairs. German uses a subtitle-frequency and model-assisted CEFR list matched to lowercase dictionary forms. Coverage varies, especially at C2. **Unlisted** means no match, not advanced vocabulary. See [data sources, changes and licenses](levels/README.md).

## Language analysis

- **German:** [spaCy’s `de_core_news_sm`](https://spacy.io/models/de#de_core_news_sm) runs locally in batches. It supplies token offsets, lemmas and contextual parts of speech. `NOUN`, `VERB`, `ADJ` and `ADV` are eligible; auxiliaries, proper nouns and grammatical categories are excluded. A short German exclusion list catches common model mistakes. A main verb such as `haben` can be included when it means “to have” but not when tagged as an auxiliary. Dictionary inflection links and the original spelling are fallbacks for missing headwords. Dictionary tags narrow matching glosses, not sentence classification.
- **Japanese:** Direct SudachiPy analysis keeps compound headwords, kana readings and native grammatical labels. The default Japanese spaCy pipeline also uses SudachiPy, but can split dictionary compounds such as `立ち上がる` into `立つ` and `上がる`. Direct SudachiPy avoids loading another trained model.
- **Adding a spaCy language:** Pin its compatible model wheel with `uv add`, register the language code, display name, unique stable Anki note type ID and model package in `analysis.LANGUAGES`, and add a source option, sample and dictionary instructions in `index.html`. Check `dictionaries.CODES`, language-specific sentence splitting, casing, POS mapping and lemma fallbacks against a real term dictionary. Add a regression test for contextual tags, inflection and the first highlighted example. Do not reuse an existing note type ID.

- Definitions are dictionary senses, not contextual translations. Review ambiguous words. Only dictionary matches are mined; some may lack a definition in a selected language. The review table previews up to four glosses per language; edit view and exports include all matching glosses.
- Word types affect mining, not the Dictionary tab. When several selected word types share a headword and reading, there is still one card. The first matching occurrence supplies its example, part of speech and definitions. The frequency includes all matching occurrences.
- Both analyzers can make mistakes. Separable verbs, capitalization, adverbial adjectives, short subtitles and ambiguous inflections can affect German results. German readings are blank. Japanese skips proper names, numbers, particles, auxiliaries and some common verbs. EPUB ruby annotations are ignored. Neither pipeline searches arbitrary multiword phrases.
- Use DRM-free XHTML EPUBs (60 MB unpacked limit), or UTF-8 text/subtitles. CP932 (Japanese) and Windows-1252 (German) are fallbacks. EPUB follows spine order. SRT uses cue order and start timestamps, joining lines within a cue but not across cues. Plain text treats line breaks as boundaries. Sentence splitting is heuristic.

## Tests

Run `uv run --locked python -m unittest -v`. Synthetic fixtures cover both languages, dictionary management, structured definitions, inflections, first-occurrence context, known words, EPUB order, subtitle timestamps and Anki exports. Tests do not need installed translation dictionaries or network access.

## Attribution

- [JMdict](https://www.edrdg.org/wiki/JMdict-EDICT_Dictionary_Project.html) is the work of the Electronic Dictionary Research and Development Group (EDRDG). See the [EDRDG licence](https://www.edrdg.org/edrdg/licence.html). [JMdict for Yomitan](https://github.com/yomidevs/jmdict-yomitan) provides the ZIP conversion.
- [Wiktionary](https://en.wiktionary.org/) contributors provide the German glosses via [Kaikki](https://kaikki.org/) and [Wiktionary-to-Yomitan](https://github.com/yomidevs/wiktionary-to-yomitan). See [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Glosses are flattened and combined for display and export.
- Dictionary indexes are local data, not bundled source files. Check each dictionary’s terms, attribution and share-alike obligations before sharing decks or indexes.
