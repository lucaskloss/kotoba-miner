"""Local dictionary catalog and Yomitan v3 term bank indexing."""
from __future__ import annotations

import hashlib
import io
import json
import re
import sqlite3
import unicodedata
import zipfile
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path

from analysis import LANGUAGES

SOURCES = {code: config.name for code, config in LANGUAGES.items()}
CODES = {"en":"eng", "fr":"fre", "fra":"fre", "de":"ger", "deu":"ger",
         "es":"spa", "nl":"dut", "nld":"dut", "ru":"rus", "hu":"hun",
         "sl":"slv", "ja":"jpn", "it":"ita", "pt":"por"}
JMDICT = "JMdict / EDRDG"


def norm(s):
    return unicodedata.normalize("NFKC", s).strip()


def metadata(db):
    meta = dict(db.execute("SELECT key,value FROM meta"))
    # Pre-Yomitan databases have only count and languages.
    return {"ready": True, "count": int(meta["count"]), "languages": json.loads(meta["languages"]),
            "title": meta.get("title", JMDICT), "source": meta.get("source", "ja"),
            "credit": meta.get("credit", JMDICT), "enabled": meta.get("enabled", "1") == "1",
            "kind": meta.get("kind", "jmdict")}


def dictionary_status(path):
    if not Path(path).exists():
        return {"ready": False, "count": 0, "languages": []}
    with closing(sqlite3.connect(path)) as db:
        return metadata(db)


def catalog(directory, source):
    if source not in SOURCES:
        raise ValueError("Choose Japanese or German as the source language.")
    paths = sorted(directory.glob(f"{source}-*.sqlite"))
    legacy = directory / "jmdict.sqlite"
    if source == "ja" and legacy.exists():
        paths.insert(0, legacy)
    return [dict(dictionary_status(path), id=path.name) for path in paths]


def status(directory, source):
    items = catalog(directory, source)
    active = [item for item in items if item["enabled"]]
    return {"ready": bool(active), "dictionaries": items,
            "count": sum(item["count"] for item in active),
            "languages": sorted({lang for item in active for lang in item["languages"]})}


def manage(directory, source, ident, action):
    if not any(item["id"] == ident for item in catalog(directory, source)):
        raise ValueError("Unknown dictionary.")
    path = directory / ident
    if action == "remove":
        path.unlink()
    elif action in ("enable", "disable"):
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('enabled',?)", (str(int(action == "enable")),))
    else:
        raise ValueError("Unknown dictionary action.")


@contextmanager
def open_dictionaries(directory, source):
    with ExitStack() as stack:
        active = [(stack.enter_context(closing(sqlite3.connect(directory / item["id"]))), item)
                  for item in catalog(directory, source) if item["enabled"]]
        if not active:
            raise ValueError(f"Import or enable a {SOURCES[source]} dictionary first.")
        yield active


def _text(node):
    """Reduce structured glosses to text, never rendering supplied HTML or URLs."""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return ''.join(_text(child) for child in node)
    if not isinstance(node, dict):
        return ''
    tag = node.get('tag')
    data = node.get('data') or {}
    if not isinstance(data, dict):
        raise TypeError('Invalid structured glossary metadata.')
    if tag in ('details', 'img') or data.get('content') in (
            'preamble', 'backlink', 'tags', 'formsTable', 'references', 'notes', 'antonyms', 'sourceLanguages'):
        return ''
    text = _text(node.get('content', node.get('text', '')))
    return text + ('\n' if tag in ('li', 'div', 'br', 'p', 'tr') else '')


def _index_bank(db, rows, source):
    if not isinstance(rows, list):
        raise TypeError('Expected a JSON array in the term bank.')
    count = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 8 or not isinstance(row[5], list):
            raise ValueError('Invalid Yomitan v3 term entry.')
        word, reading, tags, rules, score, glossary, _, _ = row
        if not isinstance(word, str) or not isinstance(reading, str) or not isinstance(score, (int, float)):
            raise TypeError('Invalid Yomitan headword, reading or score.')
        word = norm(word)
        if not word or tags == 'forms':
            continue
        definitions = []
        aliases = set()
        for gloss in glossary:
            # Yomitan inflection links: [lemma, [inflection descriptions]].
            if isinstance(gloss, list) and len(gloss) == 2 and isinstance(gloss[0], str) and isinstance(gloss[1], list):
                lemma = norm(gloss[0])
                if source != 'ja' and lemma and lemma != word and lemma not in aliases:
                    db.execute('INSERT INTO aliases VALUES (?,?)', (word.lower(), lemma))
                    aliases.add(lemma)
                continue
            definitions.extend(line.strip() for line in _text(gloss).splitlines() if line.strip())
        if not definitions:
            continue
        reading = (norm(reading) or word) if source == 'ja' else ''
        key = word if source == 'ja' else word.lower()
        db.execute('INSERT INTO entries VALUES (?,?,?,?,?,?)',
                   (key, word, reading, str(tags or rules or ''), score, json.dumps(definitions, ensure_ascii=False)))
        count += 1
    return count


def import_yomitan(blob, directory, source, target='eng', *, dest=None):
    """Build one database per dictionary. Only replace it after all banks validate."""
    if source not in SOURCES:
        raise ValueError('Unsupported source language.')
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        banks = sorted((f for f in z.infolist() if re.fullmatch(r'term_bank_[0-9]+\.json', f.filename)),
                       key=lambda f: int(f.filename[10:-5]))
        if not banks or 'index.json' not in z.namelist():
            raise ValueError('Choose a Yomitan term ZIP containing index.json and term_bank_*.json, not a frequency or kanji dictionary.')
        if (z.getinfo('index.json').file_size > 1_000_000 or sum(f.file_size for f in banks) > 1_000_000_000
                or any(f.file_size > 100_000_000 for f in banks)):
            raise ValueError('Dictionary exceeds the unpacked size limit (1 GB total, 100 MB per bank).')
        index = json.loads(z.read('index.json'))
        if not isinstance(index, dict) or index.get('format', index.get('version')) != 3 or not isinstance(index.get('title'), str):
            raise ValueError('Expected a Yomitan format 3 term dictionary with a title.')
        title = index['title'].strip()
        if not title:
            raise ValueError('Missing dictionary title.')
        declared = index.get('sourceLanguage')
        if declared and CODES.get(declared, declared) != CODES.get(source, source):
            raise ValueError(f'This dictionary declares source language {declared}, not {SOURCES[source]}.')
        target = index.get('targetLanguage') or target
        if not isinstance(target, str) or not re.fullmatch('[a-z]{2,3}', target):
            raise ValueError('Choose a definition language for this dictionary.')
        target = CODES.get(target, target)
        credit = title
        if title.startswith('JMdict'):
            credit += ' / EDRDG (https://www.edrdg.org/edrdg/licence.html)'
        elif title.startswith('wty-'):
            credit += ' / Wiktionary contributors via Kaikki.org (CC BY-SA 4.0, https://creativecommons.org/licenses/by-sa/4.0/)'
        elif index.get('attribution'):
            credit += ' / ' + str(index['attribution'])
        if dest is None:
            name = re.sub(r' \[\d{4}-\d{2}-\d{2}\]$', '', title)
            ident = hashlib.sha256(name.encode()).hexdigest()[:16]
            dest = directory / f'{source}-{target}-{ident}.sqlite'
        tmp = dest.with_suffix('.building')
        tmp.unlink(missing_ok=True)
        try:
            with closing(sqlite3.connect(tmp)) as db:
                db.executescript('''
                    CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);
                    CREATE TABLE entries(key TEXT,word TEXT,reading TEXT,pos TEXT,score REAL,defs TEXT);
                    CREATE TABLE aliases(form TEXT,lemma TEXT);
                ''')
                count = sum(_index_bank(db, json.loads(z.read(f)), source) for f in banks)
                if not count:
                    raise ValueError('No text definitions found in this term dictionary.')
                db.execute('CREATE INDEX by_key ON entries(key)')
                if source == 'ja':
                    db.execute('CREATE INDEX by_reading ON entries(reading)')
                db.execute('CREATE INDEX by_form ON aliases(form)')
                db.executemany('INSERT INTO meta VALUES (?,?)', [
                    ('count', str(count)), ('kind','yomitan'), ('title',title), ('source',source),
                    ('languages',json.dumps([target])), ('credit',credit)])
                db.commit()
            tmp.replace(dest)
        finally:
            tmp.unlink(missing_ok=True)
    return count


def lookup_terms(db, meta, word):
    if meta['source'] == 'ja':
        condition, params = 'key=? OR reading=?', (word, word)
    else:
        condition, params = 'key=?', (word.lower(),)
    rows = db.execute('SELECT word,reading,pos,defs FROM entries WHERE ' + condition + ' ORDER BY score DESC, rowid', params)
    return [{'forms':[form], 'reading':reading, 'pos':pos,
             'definitions':{meta['languages'][0]:json.loads(defs)}} for form, reading, pos, defs in rows]
