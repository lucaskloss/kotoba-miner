import gzip
import io
import json
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path

from sudachipy import dictionary

import core
import dictionaries

FIXTURE=b'''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE JMdict [<!ENTITY adv "adverb">]>
<JMdict>
<entry><k_ele><keb>'''+ '突然'.encode()+b'''</keb></k_ele><r_ele><reb>'''+ 'とつぜん'.encode()+b'''</reb></r_ele><sense><pos>&adv;</pos><gloss>suddenly</gloss><gloss xml:lang="ger">ploetzlich</gloss><gloss xml:lang="fre">soudainement</gloss></sense></entry>
'''+''.join(f'<entry><k_ele><keb>{w}</keb></k_ele><r_ele><reb>{r}</reb></r_ele><sense><gloss>{g}</gloss></sense></entry>' for w,r,g in [('食べる','たべる','to eat'),('部屋','へや','room'),('人気','にんき','popularity'),('人気','ひとけ','sign of people'),('立ち上がる','たちあがる','stand up')]).encode()+b'</JMdict>'

def epub():
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        z.writestr('mimetype','application/epub+zip')
        z.writestr('META-INF/container.xml','<container><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
        z.writestr('OPS/book.opf','<package><manifest><item id="a" href="a.xhtml"/><item id="b" href="b.xhtml"/></manifest><spine><itemref idref="b"/><itemref idref="a"/></spine></package>')
        z.writestr('OPS/a.xhtml','<html xmlns="http://www.w3.org/1999/xhtml"><body><p>部屋に<ruby>人気<rt>ひとけ</rt></ruby>がなかった。</p></body></html>')
        z.writestr('OPS/b.xhtml','<html xmlns="http://www.w3.org/1999/xhtml"><body><p>突然立ち上がった。</p></body></html>')
    return out.getvalue()

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.path=Path(self.tmp.name)/'dict.sqlite'
        self.assertEqual(core.import_dictionary(gzip.compress(FIXTURE),self.path),6)
        self.db=sqlite3.connect(self.path)
        self.tokenizer=dictionary.Dictionary().tokenizer()
    def tearDown(self):
        self.db.close();self.tmp.cleanup()
    def test_lookup(self):
        vals=core.lookup(self.db,'突然')[0]
        self.assertEqual(vals['definitions']['fre'],['soudainement'])
        self.assertEqual(vals['definitions']['ger'],['ploetzlich'])
        self.assertEqual(len(core.lookup(self.db,'人気')),2)
        self.assertEqual(core.lookup(self.db,'人気','ヒトケ')[0]['reading'],'ひとけ')
    def test_epub(self):
        rows=core.extract(epub(),'a.epub')
        self.assertEqual(rows[0][0],'突然立ち上がった。')
        self.assertEqual(rows[1][0],'部屋に人気がなかった。')
    def test_srt(self):
        data='1\n00:00:04,000 --> 00:00:05,000\n<i>突然</i>立ち上がった。\n\n2\n00:00:06,000 --> 00:00:07,000\n食べなかった。\n'
        self.assertEqual(core.extract(data.encode(),'a.srt')[0],('突然立ち上がった。','00:00:04,000'))
    def test_mine_known_export(self):
        rows=core.extract('突然立ち上がった。部屋で食べなかった。突然食べた。'.encode(),'n.txt')
        cards=core.mine(rows,self.db,self.tokenizer,{'部屋'},'n.txt')
        words={c['word']:c for c in cards}
        self.assertNotIn('部屋',words)
        self.assertEqual(words['突然']['count'],2)
        self.assertEqual(words['食べる']['count'],2)
        self.assertEqual(words['立ち上がる']['reading'],'たちあがる')
        self.assertEqual(words['食べる']['sentence'][words['食べる']['start']:words['食べる']['end']],words['食べる']['surface'])
        tsv=core.export_tsv(cards,['eng','fre']).decode()
        self.assertIn('soudainement',tsv)
        path=Path(self.tmp.name)/'deck.apkg'
        core.export_apkg(cards,['eng','fre'],'Test',path)
        with zipfile.ZipFile(path) as z:
            self.assertIn('collection.anki2',z.namelist())
            out=Path(self.tmp.name)/'anki.db';out.write_bytes(z.read('collection.anki2'))
        with closing(sqlite3.connect(out)) as db:
            self.assertEqual(db.execute('select count(*) from notes').fetchone()[0],len(cards))
            self.assertEqual(db.execute('select count(*) from cards').fetchone()[0],len(cards))
    def test_japanese_word_types(self):
        rows = [('突然部屋で食べた。','Text')]
        for category, expected in [('noun','部屋'), ('verb','食べる'), ('adverb','突然')]:
            cards = core.mine(rows,self.db,self.tokenizer,set(),'a.txt',parts_of_speech=[category])
            self.assertEqual([c['word'] for c in cards], [expected])

    def test_jlpt_levels(self):
        self.assertEqual(core.vocabulary_level('ja','曖昧','アイマイ'), 'N2')
        self.assertEqual(core.vocabulary_level('ja','あいまい','あいまい'), 'N2')
        self.assertEqual(core.vocabulary_level('ja','人気','にんき'), 'N3')
        self.assertIsNone(core.vocabulary_level('ja','人気','ひとけ'))
        cards = core.mine([('食べた。','1'), ('食べる。','2')], self.db, self.tokenizer, set(), 'a.txt')
        self.assertEqual((cards[0]['level'], cards[0]['count'], cards[0]['sentence']), ('N5', 2, '食べた。'))

    def test_first_japanese_example(self):
        cards=core.mine([('突然。','1'),('それから間もなく彼は突然立ち上がった。','2')],
                        self.db,self.tokenizer,set(),'book.epub',2)
        self.assertEqual(len(cards),1)
        self.assertEqual((cards[0]['sentence'],cards[0]['location']),('突然。','1'))

    def test_known_and_sentences(self):
        self.assertEqual(core.known_list('#separator:tab\n<b>部屋</b>\troom\n突然|とつぜん'),{'部屋','突然|とつぜん'})
        self.assertEqual(core.split_sentences('「そうだね。」彼は言った。'),['「そうだね。」','彼は言った。'])
    def test_invalid_dictionary_keeps_old(self):
        with self.assertRaises(ValueError): core.import_dictionary(b'<bad/>',self.path)
        self.assertEqual(core.dictionary_status(self.path)['count'],6)

def term(word, gloss, reading='', tags=''):
    return [word,reading,tags,'',0,[gloss],0,'']


def yomitan(rows, **index):
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w') as z:
        z.writestr('index.json',json.dumps({'format':3,'title':'Test',**index}))
        z.writestr('term_bank_1.json',json.dumps(rows[:1]))
        z.writestr('term_bank_2.json',json.dumps(rows[1:]))
    return out.getvalue()


class YomitanTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data=Path(tmp.name)

    def test_japanese_combined_and_structured_glosses(self):
        core.import_dictionary(FIXTURE,self.data/'jmdict.sqlite')
        gloss={'type':'structured-content','content':[
            {'tag':'ul','data':{'content':'glossary'},'content':[
                {'tag':'li','content':'suddenly'}, {'tag':'li','content':['all of ',{'tag':'span','content':'a sudden'}]}]},
            {'tag':'ul','data':{'content':'references'},'content':'see also'}]}
        rows=[term('突然',gloss,'とつぜん'),term('突然','突然（★）','とつぜん','forms')]
        self.assertEqual(dictionaries.import_yomitan(yomitan(rows),self.data,'ja'),1)
        with dictionaries.open_dictionaries(self.data,'ja') as sources:
            self.assertEqual(len(core.lookup(sources,'とつぜん')),2)
            cards=core.mine([('突然。','Text')],sources,dictionary.Dictionary().tokenizer(),set(),'a.txt')
        self.assertEqual(cards[0]['definitions']['eng'],['suddenly','all of a sudden'])
        self.assertIn('fre', cards[0]['definitions'])
        self.assertIn('Test',cards[0]['dictionary'])
        self.assertIn('EDRDG',cards[0]['dictionary'])

    def test_german_word_types(self):
        rows = [term(word, gloss, tags=tag) for word, gloss, tag in [
            ('Ich','ego','n neut'), ('einen','unite','v weak'), ('mit','with','prep'),
            ('Er','male','n'), ('Ihn',['er',['accusative']],'non-lemma'), ('müssen','must','v'),
            ('nicht','not','adv'), ('gewesen','been','v ptcpl'),
            ('bevor','before','conj'), ('bevor','beforehand','adv'),
            ('mit','along','adv'), ('und','and','conj'), ('Hamburg','Hamburg','name'),
            ('sie','she','pron'), ('sein','be','v irreg'), ('ist',['sein',['present']],'non-lemma'),
            ('Hund','dog','n masc'), ('Hund','surname','name'), ('schön','beautiful','adj'),
            ('schön','beautifully','adv'), ('heute','today','adv'), ('sehen','see','v'),
            ('allein','alone','adj'), ('allein','however','conj'),
            ('schlafen','sleep',''), ('laufen','run','v')]]
        dictionaries.import_yomitan(yomitan(rows),self.data,'de')
        sentences = [('Ich sehe heute einen Hund.','1'), ('Der schöne Hund schläft heute.','2'),
                     ('Sie ist nicht schön gewesen.','3'), ('Das ist sein Hund.','4'),
                     ('Ihn müssen wir finden.','5')]
        with dictionaries.open_dictionaries(self.data,'de') as sources:
            def mine(parts=None):
                return {c['word']:c for c in core.mine(sentences,sources,None,set(),'a.txt',parts_of_speech=parts)}
            self.assertEqual(set(mine()), {'Hund','sehen','heute','schön','schlafen'})
            nouns = mine(['noun'])
            self.assertEqual(set(nouns), {'Hund'})
            self.assertEqual(nouns['Hund']['definitions']['eng'], ['dog'])
            self.assertEqual((nouns['Hund']['count'], nouns['Hund']['location']), (3,'1'))
            self.assertEqual(mine(['verb'])['sehen']['surface'], 'sehe')
            self.assertEqual(mine(['adverb'])['schön']['definitions']['eng'], ['beautifully'])
            self.assertEqual(mine(['verb'])['schlafen']['surface'], 'schläft')
            self.assertEqual(mine(['adjective'])['schön']['definitions']['eng'], ['beautiful'])
            self.assertTrue(core.lookup(sources,'und'))
            mixed = core.mine([('Er ist nicht allein.','Text')],sources,None,set(),'a.txt')
            self.assertEqual([c['word'] for c in mixed], ['allein'])
            self.assertEqual(mixed[0]['definitions']['eng'], ['alone'])
            with self.assertRaises(ValueError): mine([])

    def test_contextual_spacy(self):
        rows = [term('haben','have'), term('sehen','see'), term('Essen','meal'), term('essen','eat'),
                term('schnell','fast',tags='adj'), term('schnell','quickly',tags='adv')]
        dictionaries.import_yomitan(yomitan(rows), self.data, 'de')
        sentences = [('Wir haben heute einen Hund gesehen.', '1'), ('Wir haben einen Hund.', '2'),
                     ('Das Essen ist gut.', '3'), ('Wir essen heute Brot.', '4'),
                     ('Das schnelle Auto fährt schnell.', '5')]
        with dictionaries.open_dictionaries(self.data, 'de') as sources:
            cards = {c['word']:c for c in core.mine(iter(sentences), sources, None, set(), 'a.txt')}
            self.assertEqual((cards['haben']['count'], cards['haben']['location']), (1, '2'))
            self.assertEqual(cards['sehen']['surface'], 'gesehen')
            self.assertEqual(cards['Essen']['pos'], 'noun')
            self.assertEqual(cards['essen']['pos'], 'verb')
            self.assertEqual(cards['schnell']['count'], 2)
            adv = core.mine(sentences, sources, None, set(), 'a.txt', parts_of_speech=['adverb'])
            self.assertEqual([(c['word'],c['surface'],c['count']) for c in adv], [('schnell','schnell',1)])
            self.assertEqual(adv[0]['definitions']['eng'], ['quickly'])
            self.assertEqual(adv[0]['start'], sentences[-1][0].rindex('schnell'))

    def test_cefr_levels(self):
        self.assertEqual(core.vocabulary_level('de', 'Bischof'), 'C1')
        self.assertEqual(core.vocabulary_level('de', 'bischof'), 'C1')
        self.assertIsNone(core.vocabulary_level('de', 'NichtImWortschatz123'))
        self.assertIsNone(core.vocabulary_level('fr', 'Bischof'))
        self.assertEqual(set(core._level_index('de').values()), {'A1','A2','B1','B2','C1','C2'})
        self.assertEqual(set(core._level_index('ja').values()), {'N1','N2','N3','N4','N5'})

    def test_german_first_cue_and_export(self):
        rows=[term('gehen',{'type':'text','text':'to go'},tags='v'),
              term('gingen',['gehen',['past']]),term('Haus','house'),term('Habe','possessions'),
              term('haben','to have'),term('habe',['haben',['present']])]
        dictionaries.import_yomitan(yomitan(rows,sourceLanguage='de',targetLanguage='en'),self.data,'de')
        data='1\n00:00:01,000 --> 00:00:03,000\nWir <i>gingen</i>\nnach Hause. Zwei Häuser!\n\n2\n00:00:06,000 --> 00:00:09,000\nSie gehen heute durch die Stadt.'
        sentences=core.extract(data.encode(),'test.srt','de')
        self.assertEqual(len(sentences),3)
        with dictionaries.open_dictionaries(self.data,'de') as sources:
            self.assertEqual(core.lookup(sources,'Häuser')[0]['forms'],['Haus'])
            self.assertEqual(core.lookup(sources,'habe')[0]['forms'],['haben'])
            self.assertEqual(core.lookup(sources,'Habe')[0]['forms'],['Habe'])
            cards=core.mine(sentences,sources,None,{'haus'},'test.srt')
        self.assertEqual(len(cards),1)
        c=cards[0]
        self.assertEqual((c['word'],c['surface'],c['count']),('gehen','gingen',2))
        self.assertEqual(c['level'],'A1')
        self.assertEqual((c['sentence'],c['location']),('Wir gingen nach Hause.','00:00:01,000'))
        tsv=core.export_tsv(cards,['eng']).decode()
        self.assertIn('Wir <b>gingen</b> nach Hause.',tsv)
        self.assertIn('to go',tsv)
        self.assertNotIn('JMdict',tsv)
        deck=self.data/'test.apkg'
        core.export_apkg(cards,['eng'],'German',deck)
        with zipfile.ZipFile(deck) as z:
            path=self.data/'anki.db'
            path.write_bytes(z.read('collection.anki2'))
        with closing(sqlite3.connect(path)) as db:
            mid,fields=db.execute('select mid,flds from notes').fetchone()
            self.assertEqual(mid,1914837202)
            self.assertIn('<b>gingen</b>',fields)
            self.assertIn('Test',fields)

    def test_german_text_and_epub(self):
        text='Dr. Müller liest. „Schön!“ Das kostet 2.50 Euro.'
        self.assertEqual([s for s,_ in core.extract(text.encode('cp1252'),'a.txt','de')],
                         ['Dr. Müller liest.','„Schön!“','Das kostet 2.50 Euro.'])
        out=io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(epub())) as book, zipfile.ZipFile(out,'w') as z:
            for name in book.namelist():
                z.writestr(name,'<body><p>Ein\nBuch. Noch eins.</p></body>' if name.endswith('.xhtml') else book.read(name))
        self.assertEqual(core.extract(out.getvalue(),'buch.epub','de')[:2],
                         [('Ein Buch.','Chapter 1'),('Noch eins.','Chapter 1')])

    def test_epub_named_entities(self):
        out = io.BytesIO()
        chapter = '<body><p>&bdquo;Ein&nbsp;Buch!&ldquo; A &amp; B &mdash; &lt;Text&gt;.</p></body>'
        with zipfile.ZipFile(io.BytesIO(epub())) as book, zipfile.ZipFile(out, 'w') as z:
            for name in book.namelist():
                z.writestr(name, chapter if name.endswith('.xhtml') else book.read(name))
        rows = core.extract(out.getvalue(), 'buch.epub', 'de')
        self.assertEqual(rows[:2], [('„Ein\u00a0Buch!“', 'Chapter 1'), ('A & B — <Text>.', 'Chapter 1')])
        with self.assertRaises(core.ET.ParseError):
            core._parse_chapter(b'<p>&unknown;</p>')

    def test_catalog_languages_and_updates(self):
        for target,gloss in [('en','house'),('fr','maison')]:
            dictionaries.import_yomitan(yomitan([term('Haus',gloss,tags='n neut')],targetLanguage=target),self.data,'de')
        status=dictionaries.status(self.data,'de')
        self.assertEqual(status['languages'],['eng','fre'])
        self.assertFalse(dictionaries.status(self.data,'ja')['ready'])
        with self.assertRaises(ValueError):
            dictionaries.import_yomitan(yomitan([term('Haus','house'),['broken']]),self.data,'de')
        with self.assertRaises(ValueError):
            dictionaries.import_yomitan(yomitan([term('Haus','house')],sourceLanguage='de'),self.data,'ja')
        with dictionaries.open_dictionaries(self.data,'de') as sources:
            cards=core.mine([('Haus.','Text')],sources,None,set(),'a.txt')
            self.assertEqual(cards[0]['definitions'],{'eng':['house'],'fre':['maison']})
        ident=status['dictionaries'][0]['id']
        dictionaries.manage(self.data,'de',ident,'disable')
        self.assertEqual(dictionaries.status(self.data,'de')['languages'],['fre'])
        dictionaries.manage(self.data,'de',ident,'enable')
        self.assertEqual(dictionaries.status(self.data,'de')['count'],2)
        with self.assertRaises(ValueError):
            dictionaries.manage(self.data,'ja',ident,'remove')
        dictionaries.manage(self.data,'de',ident,'remove')
        self.assertEqual(dictionaries.status(self.data,'de')['count'],1)


class TruncateSentenceTests(unittest.TestCase):
    def test_german_word_truncation(self):
        words = ['eins', 'zwei', 'drei', 'vier', 'fünf', 'sechs', 'sieben', 'acht', 'neun', 'zehn']
        sentence = ' '.join(words)

        # Within limit -> unchanged
        self.assertEqual(core.truncate_sentence(sentence, 0, 4, 10, 'de'), (sentence, 0, 4))
        self.assertEqual(core.truncate_sentence(sentence, 0, 4, None, 'de'), (sentence, 0, 4))

        # Case 1: Beginning fits ('zwei' is word index 1)
        start = sentence.index('zwei')
        text, a, b = core.truncate_sentence(sentence, start, start + 4, 5, 'de')
        self.assertEqual(text, 'eins zwei drei vier fünf …')
        self.assertEqual(text[a:b], 'zwei')

        # Case 2: End fits ('neun' is word index 8)
        start = sentence.index('neun')
        text, a, b = core.truncate_sentence(sentence, start, start + 4, 5, 'de')
        self.assertEqual(text, '… sechs sieben acht neun zehn')
        self.assertEqual(text[a:b], 'neun')

        # Case 3: Both sides too long ('sechs' is word index 5)
        sentence11 = ' '.join(words + ['elf'])
        start = sentence11.index('sechs')
        text, a, b = core.truncate_sentence(sentence11, start, start + 5, 5, 'de')
        self.assertEqual(text, '… vier fünf sechs sieben acht …')
        self.assertEqual(text[a:b], 'sechs')

    def test_japanese_char_truncation(self):
        sentence = 'あいうえおかきくけこさしすせそたちつてと'
        # Beginning fits
        text, a, b = core.truncate_sentence(sentence, 2, 4, 8, 'ja')
        self.assertEqual(text, 'あいうえおかきく…')
        self.assertEqual(text[a:b], 'うえ')

        # End fits
        text, a, b = core.truncate_sentence(sentence, 16, 18, 8, 'ja')
        self.assertEqual(text, '…すせそたちつてと')
        self.assertEqual(text[a:b], 'ちつ')

        # Middle (symmetric)
        text, a, b = core.truncate_sentence(sentence, 9, 11, 6, 'ja')
        self.assertEqual(text, '…くけこさしす…')
        self.assertEqual(text[a:b], 'こさ')

    def test_export_tsv_truncates(self):
        sentence = 'eins zwei drei vier fünf sechs sieben acht neun zehn'
        start = sentence.index('zwei')
        card = {
            'word': 'zwei', 'reading': '', 'definitions': {'eng': ['two']},
            'pos': 'noun', 'sentence': sentence, 'start': start, 'end': start + 4,
            'source': 'book.epub', 'location': 'Chapter 1', 'count': 1, 'language': 'de',
        }
        tsv = core.export_tsv([card], ['eng'], max_sentence=4).decode('utf-8')
        self.assertIn('eins <b>zwei</b> drei vier …', tsv)
        self.assertNotIn('zehn', tsv)


if __name__=='__main__': unittest.main()
