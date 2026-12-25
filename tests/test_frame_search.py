"""Frame search contract; the vision model and the film catalogue are fixtures here."""
import json,sys,unittest
from pathlib import Path
from unittest.mock import AsyncMock,patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
import frame_search as frames
from google_pool import GoogleCallError
from source_parser import SourceError

JPEG=b'\xff\xd8\xff\xe0'+b'0'*64
def answer(*rows):return {'candidates':[{'content':{'parts':[{'text':'мысли','thought':True},{'text':json.dumps({'candidates':list(rows)})}]}}]}
def guess(**over):return {'kind':'tv','title':'굿캐스팅','titleEn':'Good Casting','titleRu':'Хороший кастинг','year':2020,'confidence':'high','why':'Вывеска агентства','extra':1,**over}
def film(identity,russian,original,year,kind='Series'):return {'id':identity,'type':kind,'title':{'russian':russian,'original':original},'year':year,'countries':[{'name':'Корея Южная'}],'genres':[{'name':'драма'}]}
def found(*items):return {'data':{'items':list(items)}}

class FrameSearch(unittest.TestCase):
    def setUp(self):
        app=FastAPI();frames.install(app,lambda:'owner');self.client=TestClient(app)
    def send(self,data=JPEG):return self.client.post('/discovery/frame',content=data,headers={'Content-Type':'application/octet-stream'})

    def test_only_titles_the_catalogue_knows_come_back(self):
        rows=answer(guess(),guess(title='Invented',titleEn='Invented',titleRu='Выдумка'))
        catalogue=lambda provider,query,kind:found(film(1272385,'Хороший кастинг','Good Casting',2020)) if query=='Хороший кастинг' else found()
        with patch('google_pool.server_generate',AsyncMock(return_value=rows)) as ask,patch('metadata_catalog.metadata',side_effect=catalogue):
            reply=self.send()
        self.assertEqual(reply.status_code,200)
        [match]=reply.json()['matches']
        self.assertEqual((match['item']['id'],match['item']['title'],match['confidence'],match['why']),('kinobox:1272385','Хороший кастинг','high','Вывеска агентства'))
        self.assertEqual(ask.await_args.args[0],'gemini-3.5-flash-lite')

    def test_the_same_name_of_another_year_or_type_is_not_a_match(self):
        [proposal]=frames.proposals(answer(guess()))
        for row in (film(1,'Хороший кастинг','Good Casting',2011),film(2,'Хороший кастинг','Good Casting',2020,'Film'),film(3,'Хороший кастинг 2','Better Casting',2020),film(4,'Хороший кастинг','Good Casting',None)):
            with self.subTest(row['id']),patch('metadata_catalog.metadata',return_value=found(row)):
                self.assertIsNone(frames.confirm(proposal))

    def test_a_neighbouring_year_and_the_letter_yo_still_match(self):
        [proposal]=frames.proposals(answer(guess(titleRu='Чёрный пёс',titleEn='Black Dog',year=2020)))
        with patch('metadata_catalog.metadata',return_value=found(film(5,'Черный пес','Black Dog',2019))):
            self.assertEqual(frames.confirm(proposal)['id'],'kinobox:5')

    def test_one_failed_search_moves_on_to_the_next_name(self):
        [proposal]=frames.proposals(answer(guess()))
        with patch('metadata_catalog.metadata',side_effect=[SourceError('нет ответа'),found(film(6,'Хороший кастинг','Good Casting',2020))]):
            self.assertEqual(frames.confirm(proposal)['id'],'kinobox:6')

    def test_the_same_title_is_listed_once(self):
        with patch.object(frames,'confirm',return_value={'id':'kinobox:1'}):
            self.assertEqual(len(frames.matches([{'confidence':'high','why':''},{'confidence':'low','why':''}])),1)

    def test_malformed_guesses_are_dropped_and_a_broken_answer_is_an_error(self):
        rows=frames.proposals(answer(guess(kind='anime'),guess(year='2020'),guess(title='',titleEn='',titleRu=''),guess(confidence='certain')))
        self.assertEqual([row['confidence'] for row in rows],['low'])
        self.assertEqual(frames.proposals(answer('text')),[]);self.assertEqual(frames.proposals(answer()),[])
        self.assertEqual(len(frames.proposals(answer(*[guess()]*6))),4)
        for broken in ({},{'candidates':[]},{'candidates':[{'content':{'parts':[{'text':'{'}]}}]}):
            with self.assertRaises(HTTPException) as caught:frames.proposals(broken)
            self.assertEqual(caught.exception.status_code,502)

    def test_other_files_never_reach_the_model(self):
        with patch('google_pool.server_generate',AsyncMock()) as ask:
            for data in (b'',b'<svg/>',b'GIF89a'+b'0'*20,JPEG+b'0'*frames.LIMIT):self.assertEqual(self.send(data).status_code,422)
        ask.assert_not_awaited()

    def test_quota_and_missing_keys_keep_their_own_status(self):
        for given,expected in ((429,429),(422,422),(503,503),(500,502),(403,502)):
            with self.subTest(given),patch('google_pool.server_generate',AsyncMock(side_effect=GoogleCallError(given,'нет'))):
                self.assertEqual(self.send().status_code,expected)

    def test_the_place_is_free_again_after_an_error(self):
        with patch('google_pool.server_generate',AsyncMock(side_effect=GoogleCallError(500,'нет'))):
            for _ in range(5):self.assertEqual(self.send().status_code,502)

if __name__=='__main__':unittest.main()
