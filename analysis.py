"""Local sentence analysis. Dictionary lookup and card creation live in core."""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache


@dataclass(frozen=True)
class Language:
    name: str
    note_type_id: int
    spacy_model: str | None = None


LANGUAGES = {
    'ja': Language('Japanese', 1914837201),
    'de': Language('German', 1914837202, 'de_core_news_sm'),
}

SPACY_POS = {'NOUN':'noun', 'VERB':'verb', 'ADJ':'adjective', 'ADV':'adverb'}
CONTENT_POS = frozenset(SPACY_POS.values())
JAPANESE_POS = {'名詞':'noun', '動詞':'verb', '形容詞':'adjective', '形状詞':'adjective', '副詞':'adverb'}
JP = re.compile(r'[\u3040-\u30ff\u3400-\u9fff々〆]')


@dataclass(frozen=True)
class Token:
    lemma: str
    pos: str
    start: int
    end: int
    reading: str = ''
    native_pos: str = ''


@cache
def japanese_tokenizer():
    from sudachipy import dictionary
    return dictionary.Dictionary().tokenizer()


@cache
def spacy_pipeline(language):
    import spacy
    model = LANGUAGES[language].spacy_model
    if not model:
        raise ValueError(f'No spaCy model configured for {language}.')
    try:
        return spacy.load(model, exclude=['parser', 'ner'])
    except OSError as exc:
        raise ValueError(f'Cannot load {model}. Run uv sync --locked and restart Kotoba Miner.') from exc


def _japanese_tokens(sentence, tokenizer, parts):
    if not JP.search(sentence):
        return
    for m in tokenizer.tokenize(sentence):
        native, subtype = m.part_of_speech()[:2]
        pos = JAPANESE_POS.get(native)
        if pos is None or pos not in parts or subtype in {'数詞', '固有名詞'}:
            continue
        lemma = m.dictionary_form()
        if not JP.search(lemma):
            continue
        if native == '動詞' and subtype == '非自立可能' and lemma in {'する','いる','ある','なる','おる','くる','いく'}:
            continue
        yield Token(lemma, pos, m.begin(), m.end(), m.reading_form(), native)


# The small German model sometimes assigns content tags to particles and
# sentence-initial pronouns. Do not use the full stop list: it drops real verbs.
DE_FUNCTION_WORDS = frozenset('''
    der die das den dem des ein eine einen einem einer eines
    ich mich mir du dich dir er ihn ihm sie es wir uns ihr euch ihnen sich man
    und oder aber denn dass daß wenn weil
    zu mit von bei im am zum zur aus für auch ja nein nicht
'''.split())
DE_MODALS = frozenset({'dürfen', 'können', 'mögen', 'müssen', 'sollen', 'wollen'})


def _spacy_tokens(doc, language, parts):
    for t in doc:
        pos = SPACY_POS.get(t.pos_)
        if pos is None or pos not in parts or not any(c.isalpha() for c in t.text):
            continue
        lemma = t.lemma_ or t.text
        if language == 'de':
            # Some German nominalizations have a lowercase verb lemma (Essen).
            if pos == 'noun':
                lemma = lemma[:1].upper() + lemma[1:]
            if t.lower_ in DE_FUNCTION_WORDS or lemma.lower() in DE_FUNCTION_WORDS:
                continue
            if t.tag_.startswith('VM') or (pos == 'verb' and lemma.lower() in DE_MODALS):
                continue
        yield Token(lemma, pos, t.idx, t.idx + len(t.text))


def analyze(sentences, language, parts, analyzer=None):
    """Stream (sentence, location, tokens) in source order, using original offsets."""
    if language == 'ja':
        tokenizer = analyzer if analyzer is not None else japanese_tokenizer()
        for sentence, location in sentences:
            yield sentence, location, _japanese_tokens(sentence, tokenizer, parts)
    else:
        pipeline = analyzer if analyzer is not None else spacy_pipeline(language)
        # Keep cue/chapter metadata attached without concatenating a whole book.
        for doc, location in pipeline.pipe(sentences, as_tuples=True, batch_size=64):
            yield doc.text, location, _spacy_tokens(doc, language, parts)
