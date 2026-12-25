"""Local Japanese and German vocabulary mining and Anki export."""
from __future__ import annotations

import csv
import gzip
import hashlib
import html
import html.entities
import io
import json
import posixpath
import re
import sqlite3
import zipfile
from collections import defaultdict
from functools import cache
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.parsers.expat import errors as xml_errors

from analysis import CONTENT_POS, LANGUAGES, analyze, spacy_pipeline
from dictionaries import JMDICT, import_yomitan, lookup_terms, metadata, norm
from dictionaries import dictionary_status as dictionary_status

LANGS = {"eng":"English","fre":"French","ger":"German","spa":"Spanish","dut":"Dutch","rus":"Russian","hun":"Hungarian","slv":"Slovenian","jpn":"Japanese","ita":"Italian","por":"Portuguese"}
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

BLOCKS = {"p","div","section","article","li","h1","h2","h3","h4","h5","h6","blockquote","br","tr"}
LIMIT = 60_000_000

def hira(s):
    return ''.join(chr(ord(c)-96) if 'ァ' <= c <= 'ヶ' else c for c in s)

LEVEL_FILES = {'ja': 'jlpt.tsv', 'de': 'cefr-de.tsv'}


@cache
def _level_index(language):
    path = Path(__file__).parent / 'levels' / LEVEL_FILES[language]
    index = {}
    with path.open(encoding='utf-8') as stream:
        for row in csv.reader(stream, delimiter='\t'):
            if language == 'ja':
                word, reading, level = row
                index[(norm(word), hira(norm(reading)))] = level
            else:
                word, level = row
                index[(norm(word).lower(), '')] = level
    return index


def vocabulary_level(language, word, reading=''):
    """Return the list's estimated band, never inferring a level from frequency."""
    if language not in LEVEL_FILES:
        return None
    key = (norm(word), hira(norm(reading))) if language == 'ja' else (norm(word).lower(), '')
    return _level_index(language).get(key)


def local(tag):
    return tag.rsplit('}', 1)[-1]
def split_sentences(s, language='ja'):
    # Keep quotes attached to their sentence and do not split on a closing quote alone.
    out=[]
    for paragraph in s.splitlines():
        start=0
        boundary = r'[。！？!?]+[」』）】”’]*'
        if language != 'ja':
            boundary = r'[.!?…]+[“”‘’»«")\]]*(?=\s|$)'
        for m in re.finditer(boundary, paragraph):
            if language == 'de' and m.group() == '.' and re.search(r'\b(?:Dr|Prof|bzw|usw|ca|z|B|u|a|d|h|Nr|Str)$', paragraph[:m.start()]):
                continue
            piece=paragraph[start:m.end()].strip()
            if piece: out.append(piece)
            start=m.end()
        if paragraph[start:].strip(): out.append(paragraph[start:].strip())
    return out

def _parse_chapter(data):
    # EPUB XHTML can use named HTML entities without a local DTD. Numeric
    # references keep escaped markup as text, without fetching external DTDs.
    def numeric(match):
        code = html.entities.name2codepoint.get(match[1].decode('ascii'))
        return f'&#{code};'.encode('ascii') if code is not None else match[0]

    try:
        return ET.fromstring(data)
    except ET.ParseError as exc:
        if exc.code != xml_errors.codes[xml_errors.XML_ERROR_UNDEFINED_ENTITY]:
            raise
        return ET.fromstring(re.sub(rb'&([A-Za-z][A-Za-z0-9]*);', numeric, data))


def extract(data: bytes, filename: str, language='ja'):
    """Return [(sentence, source location)] in spine/subtitle order."""
    ext = Path(filename).suffix.lower()
    joiner = '' if language == 'ja' else ' '
    if ext == ".epub":
        out=[]
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(x.file_size for x in z.infolist()) > LIMIT:
                raise ValueError("EPUB expands beyond the 60 MB text/archive safety limit.")
            root=ET.fromstring(z.read("META-INF/container.xml"))
            opf=next(e.attrib["full-path"] for e in root.iter() if local(e.tag)=="rootfile")
            package=ET.fromstring(z.read(opf))
            manifests={e.attrib.get("id"):e.attrib.get("href","") for e in package.iter() if local(e.tag)=="item"}
            spine=[e.attrib.get("idref") for e in package.iter() if local(e.tag)=="itemref" and e.attrib.get("linear","yes")!="no"]
            from urllib.parse import unquote
            for i, ident in enumerate(spine,1):
                path=posixpath.normpath(posixpath.join(posixpath.dirname(opf),unquote(manifests.get(ident,"").split("#")[0])))
                try: doc=_parse_chapter(z.read(path))
                except (ET.ParseError,KeyError) as e: raise ValueError(f"Cannot read EPUB chapter {i}: {path}. {e}") from e
                body=next((e for e in doc.iter() if local(e.tag)=="body"),doc)
                title=next(("".join(e.itertext()).strip() for e in body.iter() if local(e.tag) in {"h1","h2"}),"")
                parts=[]
                def walk(e, parts=parts):
                    tag=local(e.tag)
                    if tag in {"rt","rp","rtc","script","style","nav"}: return
                    if tag in BLOCKS: parts.append("\n")
                    if e.text: parts.append(re.sub(r"\s*\n\s*",joiner,e.text))
                    for c in e:
                        walk(c)
                        if c.tail: parts.append(re.sub(r"\s*\n\s*",joiner,c.tail))
                    if tag in BLOCKS: parts.append("\n")
                walk(body)
                loc=f"Chapter {i}" + (f" · {title[:80]}" if title else "")
                out.extend((s,loc) for s in split_sentences("".join(parts),language))
        return out
    try: text=data.decode("utf-8-sig")
    except UnicodeDecodeError:
        fallback = 'cp932' if language == 'ja' else 'cp1252'
        try: text=data.decode(fallback)
        except UnicodeDecodeError as e: raise ValueError(f"Use UTF-8 or {fallback} text files.") from e
    text=text.replace("\r\n","\n").replace("\r","\n")
    if ext==".srt":
        out=[]
        for block in re.split(r"\n\s*\n",text.strip()):
            lines=block.splitlines()
            ix=next((i for i,l in enumerate(lines) if "-->" in l),None)
            if ix is None: continue
            stamp=lines[ix].split("-->")[0].strip()
            spoken=html.unescape(re.sub(r"<[^>]+>|\{\\[^}]+\}","",joiner.join(lines[ix+1:])))
            out.extend((s,stamp) for s in split_sentences(spoken,language))
        return out
    if ext!=".txt": raise ValueError("Please choose an EPUB, SRT or TXT file.")
    return [(s,"Text") for s in split_sentences(text,language)]

def known_list(text):
    vals=set()
    for line in text.lstrip('\ufeff').splitlines():
        if not line.strip() or line.startswith("#"): continue
        # Anki notes exported with tab-separated fields: first field must be the target word.
        field=next(csv.reader([line],delimiter="\t"))[0]
        field=norm(html.unescape(re.sub(r"<[^>]*>","",field)))
        if field: vals.add(field)
    return vals

def import_dictionary(blob, dest, language='ja', target='eng'):
    """Index one dictionary at an explicit destination (including classic JMdict)."""
    dest=Path(dest)
    if blob.startswith(b'PK'):
        return import_yomitan(blob, dest.parent, language, target, dest=dest)
    if language != 'ja':
        raise ValueError('German dictionaries must be Yomitan term ZIPs.')
    tmp=dest.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    src=io.BytesIO(blob)
    if blob[:2]==b"\x1f\x8b": src=gzip.GzipFile(fileobj=src)
    db=sqlite3.connect(tmp)
    try:
        db.executescript("CREATE TABLE entries(id INTEGER PRIMARY KEY, data TEXT NOT NULL); CREATE TABLE terms(term TEXT NOT NULL, id INTEGER NOT NULL); CREATE TABLE meta(key TEXT PRIMARY KEY,value TEXT);")
        count=0; languages=set()
        context=ET.iterparse(src,events=("start","end"))
        _, root=next(context)
        if local(root.tag)!="JMdict": raise ValueError("Expected the classic JMdict XML file (JMdict.gz).")
        for event,e in context:
            if event!="end" or local(e.tag)!="entry": continue
            kanji=[k.text for k in e.findall("k_ele/keb") if k.text]
            readings=[{"text":r.findtext("reb",""),"restrict":[t.text for t in r.findall("re_restr")],"kana_only":r.find("re_nokanji") is not None} for r in e.findall("r_ele")]
            senses=[]
            for s in e.findall("sense"):
                defs=defaultdict(list)
                for g in s.findall("gloss"):
                    lang=g.get(XML_LANG,"eng")
                    if g.text:
                        defs[lang].append(g.text); languages.add(lang)
                senses.append({"defs":dict(defs),"kanji":[t.text for t in s.findall("stagk")],"reading":[t.text for t in s.findall("stagr")]})
            if readings and senses:
                count+=1
                db.execute("INSERT INTO entries VALUES (?,?)",(count,json.dumps({"kanji":kanji,"readings":readings,"senses":senses},ensure_ascii=False)))
                db.executemany("INSERT INTO terms VALUES (?,?)",[(norm(t),count) for t in set(kanji+[r["text"] for r in readings]) if t])
            root.clear()
        if not count: raise ValueError("No JMdict entries found. Use the classic JMdict.gz file.")
        db.execute("CREATE INDEX term_idx ON terms(term)")
        db.executemany("INSERT INTO meta VALUES (?,?)",[("count",str(count)),("languages",json.dumps(sorted(languages)))])
        db.commit(); db.close(); tmp.replace(dest)
        return count
    except BaseException:
        db.close(); tmp.unlink(missing_ok=True); raise

def _lookup_jmdict(db, word):
    candidates=[]
    for (raw,) in db.execute("SELECT e.data FROM terms t JOIN entries e ON t.id=e.id WHERE t.term=?",(norm(word),)):
        entry=json.loads(raw)
        for r in entry["readings"]:
            reading=r["text"]
            if word in entry["kanji"]:
                if r["kana_only"] or (r["restrict"] and word not in r["restrict"]): continue
            elif norm(reading)!=norm(word): continue
            definitions=defaultdict(list)
            for s in entry["senses"]:
                if s["kanji"] and word not in s["kanji"]: continue
                if s["reading"] and reading not in s["reading"]: continue
                for lang, glosses in s["defs"].items():
                    for g in glosses:
                        if g not in definitions[lang]: definitions[lang].append(g)
            if definitions: candidates.append({"reading":reading,"definitions":dict(definitions),"forms":entry["kanji"]})
    return candidates


def _sources(db):
    return [(db, metadata(db))] if isinstance(db, sqlite3.Connection) else db


def _matches(sources, word):
    matches = []
    for db, meta in sources:
        rows = _lookup_jmdict(db, word) if meta['kind'] == 'jmdict' else lookup_terms(db, meta, word)
        for row in rows:
            row['dictionary'] = meta['credit']
            matches.append(row)
    return matches


def _aliases(sources, word):
    for db, _ in sources:
        for (lemma,) in db.execute('SELECT lemma FROM aliases WHERE form=?', (word.lower(),)):
            yield lemma


def _word_lookup(sources, word):
    # The dictionary tab has no sentence context. Prefer an exact headword,
    # then dictionary inflections, then the model's isolated-word lemma.
    direct = _matches(sources, word)
    exact = [m for m in direct if m['forms'][0] == word]
    if exact and not all({'sg', 'pl'}.intersection(m['pos'].split()) for m in exact):
        return exact
    if not exact and word[:1].isupper() and direct:
        return direct
    for lemma in dict.fromkeys(_aliases(sources, word)):
        found = _matches(sources, lemma)
        if found:
            return [m for m in found if m['forms'][0] == lemma] or found
    if word and not any(c.isspace() for c in word):
        doc = spacy_pipeline(sources[0][1]['source'])(word)
        if len(doc) == 1 and doc[0].lemma_:
            found = _matches(sources, norm(doc[0].lemma_))
            if found:
                return [m for m in found if m['forms'][0] == doc[0].lemma_] or found
    return exact or direct


def lookup(db, word, preferred='', strict=False):
    sources = _sources(db)
    word = norm(word)
    if sources[0][1]['source'] != 'ja':
        return _word_lookup(sources, word)
    candidates = _matches(sources, word)
    if preferred:
        matching = [c for c in candidates if hira(c['reading']) == hira(preferred)]
        if matching or strict:
            candidates = matching
    return candidates


def _japanese_matches(sources, word, surface, reading):
    # Inflected readings describe the surface, not the headword. Match stems.
    if norm(surface) == word:
        return lookup(sources, word, reading)
    found = lookup(sources, word)
    actual = hira(reading)

    def prefix(match):
        n = 0
        for a, b in zip(hira(match['reading']), actual):
            if a != b:
                break
            n += 1
        return n

    best = max(map(prefix, found), default=0)
    return [m for m in found if prefix(m) == best]


# Dictionary tags can narrow translations, but never decide which tokens to mine.
GLOSS_POS = {'n':'noun', 'v':'verb', 'vi':'verb', 'vt':'verb', 'adj':'adjective', 'adv':'adverb'}
NON_CONTENT = {'name', 'prop-n', 'artic', 'article', 'pron', 'det', 'prep', 'postp', 'conj', 'ptcl', 'num', 'intj'}


def _glosses(matches, pos):
    selected, related = [], []
    for match in matches:
        tags = match['pos'].lower().split()
        tag = tags[0] if tags else ''
        category = GLOSS_POS.get(tag, tag)
        if category in NON_CONTENT:
            continue
        if category == pos or category not in CONTENT_POS:
            selected.append(match)
        elif {category, pos} == {'adjective', 'adverb'}:
            # German dictionaries often list adverbial adjectives only as ADJ.
            related.append(match)
    return selected or related


def _lexical_matches(sources, lemma, surface, pos):
    def candidates():
        yield lemma
        yield from _aliases(sources, surface)
        yield surface

    tried = set()
    for form in candidates():
        if form.lower() in tried:
            continue
        tried.add(form.lower())
        matches = _glosses(_matches(sources, form), pos)
        if matches:
            exact = [m for m in matches if m['forms'][0] == form]
            return exact or [m for m in matches if m['forms'][0] == matches[0]['forms'][0]]
    return []


def mine(sentences, db, tokenizer, known, source, min_count=1, parts_of_speech=None):
    sources = _sources(db)
    language = sources[0][1]['source']
    japanese = language == 'ja'
    parts = CONTENT_POS if parts_of_speech is None else set(parts_of_speech)
    if not parts or not parts <= CONTENT_POS:
        raise ValueError('Select at least one valid word type.')
    if not japanese:
        known = {w.lower() for w in known}
    results = {}; cache = {}
    for sentence, location, tokens in analyze(sentences, language, parts, tokenizer):
        for token in tokens:
            start, end = token.start, token.end
            surface = sentence[start:end]
            lemma = norm(token.lemma)
            pos = token.native_pos or token.pos
            cache_key = (lemma, surface, pos, token.reading)
            if cache_key not in cache:
                cache[cache_key] = (_japanese_matches(sources, lemma, surface, token.reading) if japanese
                                    else _lexical_matches(sources, lemma, norm(surface), pos))
            matches = cache[cache_key]
            if not matches:
                continue
            word = lemma if japanese else matches[0]['forms'][0]
            reading = hira(matches[0]['reading'])
            if (word if japanese else word.lower()) in known or f'{word}|{reading}' in known:
                continue
            key = (word, reading)
            if key in results:
                results[key]['count'] += 1
                continue
            defs = defaultdict(list)
            credits = []
            for match in matches:
                if hira(match['reading']) != reading: continue
                if match['dictionary'] not in credits: credits.append(match['dictionary'])
                for lang, values in match['definitions'].items():
                    for val in values:
                        if val not in defs[lang]: defs[lang].append(val)
            results[key] = {'word':word, 'reading':reading, 'definitions':dict(defs), 'pos':pos,
                            'level':vocabulary_level(language, word, reading),
                            'sentence':sentence, 'surface':sentence[start:end], 'start':start, 'end':end,
                            'location':location, 'source':source, 'count':1, 'language':language,
                            'dictionary':' · '.join(credits), 'ambiguity':len({x['reading'] for x in matches})>1}
    return sorted((v for v in results.values() if v["count"]>=min_count),key=lambda v:(-v["count"],v["word"],v["reading"]))

def truncate_sentence(sentence, start, end, max_length=None, language='ja'):
    """Trim a long sentence around [start, end], returning (text, new_start, new_end).

    Uses words for spaced languages and characters for Japanese. Tries keeping
    the beginning first, then the end, then a symmetric window around the target.
    """
    if not max_length or max_length <= 0 or not (0 <= start <= end <= len(sentence)):
        return sentence, start, end
    if language == 'ja':
        if len(sentence) <= max_length:
            return sentence, start, end
        target_len = end - start
        if target_len >= max_length:
            win_start, win_end = start, end
        elif end <= max_length:
            win_start, win_end = 0, max_length
        elif start >= len(sentence) - max_length:
            win_start, win_end = len(sentence) - max_length, len(sentence)
        else:
            remaining = max_length - target_len
            before = remaining // 2
            win_start = start - before
            win_end = end + (remaining - before)
        prefix = '…' if win_start > 0 else ''
        suffix = '…' if win_end < len(sentence) else ''
        trimmed = prefix + sentence[win_start:win_end] + suffix
        return trimmed, len(prefix) + (start - win_start), len(prefix) + (end - win_start)

    spans = [(m.start(), m.end()) for m in re.finditer(r'\S+', sentence)]
    total = len(spans)
    if total <= max_length:
        return sentence, start, end
    target_lo = next((i for i, (s, e) in enumerate(spans) if e > start), 0)
    target_hi = next((i for i in range(total - 1, -1, -1) if spans[i][0] < end), target_lo)
    if target_hi < target_lo:
        target_hi = target_lo
    target_words = target_hi - target_lo + 1
    if target_words >= max_length:
        lo, hi = target_lo, target_hi + 1
    elif target_hi < max_length:
        lo, hi = 0, max_length
    elif target_lo >= total - max_length:
        lo, hi = total - max_length, total
    else:
        remaining = max_length - target_words
        before = remaining // 2
        lo = target_lo - before
        hi = target_hi + 1 + (remaining - before)
    char_start, char_end = spans[lo][0], spans[hi - 1][1]
    prefix = '… ' if lo > 0 else ''
    suffix = ' …' if hi < total else ''
    trimmed = prefix + sentence[char_start:char_end] + suffix
    return trimmed, len(prefix) + (start - char_start), len(prefix) + (end - char_start)


def fields(card,languages,max_sentence=None):
    esc=lambda x:html.escape(str(x))
    sentence=card["sentence"]; a=card["start"]; b=card["end"]
    if not (0<=a<=b<=len(sentence)): a=b=0
    sentence, a, b = truncate_sentence(sentence, a, b, max_sentence, card.get('language', 'ja'))
    example=esc(sentence[:a])+"<b>"+esc(sentence[a:b])+"</b>"+esc(sentence[b:])
    defs=[]
    for lang in languages:
        vals=card["definitions"].get(lang,[])
        if vals: defs.append(f"<b>{esc(LANGS.get(lang,lang))}:</b> "+esc("; ".join(vals)))
    if not defs: defs=["No dictionary definition for selected languages."]
    return [esc(card["word"]),esc(card["reading"]),"<br>".join(defs),example,esc(card["pos"]),esc(card["source"]+" · "+card["location"]),str(card["count"]),esc(card.get('dictionary', JMDICT))]

def export_tsv(cards,languages,max_sentence=None):
    buf=io.StringIO(newline="")
    buf.write("#separator:tab\n#html:true\n#columns:Word\tReading\tDefinition\tSentence\tPart of speech\tSource\tOccurrences\tDictionary\n")
    w=csv.writer(buf,delimiter="\t",lineterminator="\n")
    for card in cards: w.writerow(fields(card,languages,max_sentence))
    return buf.getvalue().encode("utf-8")

def export_apkg(cards,languages,deck_name,path,max_sentence=None):
    import genanki
    language = cards[0].get('language', 'ja')
    config = LANGUAGES[language]
    guid_prefix = 'kotoba-miner' if language == 'ja' else f'kotoba-miner-{language}'
    model=genanki.Model(config.note_type_id, f'Hon Miner · {config.name}',fields=[{"name":x} for x in ["Word","Reading","Definition","Sentence","Part of speech","Source","Occurrences","Dictionary"]],templates=[{"name":"Vocabulary","qfmt":"<div class=word>{{Word}}</div><div class=sentence>{{Sentence}}</div>","afmt":"{{FrontSide}}<hr id=answer><div class=reading>{{Reading}}</div><div class=defs>{{Definition}}</div><div class=meta>{{Part of speech}} · {{Source}} · ×{{Occurrences}}<br>{{Dictionary}}</div>"}],css=".card{font-family:Arial,sans-serif;font-size:20px;text-align:center;padding:24px}.word{font-size:42px;font-weight:600;margin:12px}.sentence{font-size:23px;line-height:1.6;margin:18px}.sentence b{color:#537cbf}.reading{font-size:26px;margin:12px}.defs{line-height:1.6}.meta{font-size:12px;opacity:.7;margin-top:18px}")
    deck=genanki.Deck(int.from_bytes(hashlib.sha256(deck_name.encode()).digest()[:4],"big") & 0x7fffffff or 1,deck_name)
    for card in cards:
        deck.add_note(genanki.Note(model=model,fields=fields(card,languages,max_sentence),guid=genanki.guid_for(guid_prefix,card["word"],card["reading"])))
    genanki.Package(deck).write_to_file(str(path))
