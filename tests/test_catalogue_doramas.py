"""Dorama feed and section. TVmaze, Wikidata and Kinobox answers are fixtures."""
import sqlite3,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import catalogue_doramas as doramas
import content_catalog
from source_parser import SourceError,SourceRateLimitError

def show(identity,name='Good Casting',code='KR',**extra):
    return {'id':identity,'name':name,'type':'Scripted','language':'Korean','genres':['Drama'],'status':'Ended','premiered':'2020-04-27','ended':'2020-06-16','weight':40,
        'network':{'name':'SBS','country':{'code':code}} if code else None,'webChannel':None,'externals':{'imdb':f'tt{identity:07d}'},'rating':{'average':7.4},
        'image':{'original':'https://static.tvmaze.com/a.jpg'},'summary':'<p>Agents &amp; spies.</p>','url':f'https://www.tvmaze.com/shows/{identity}/x',**extra}
def entry(identity,russian,original,year=2020,country='Корея Южная',kind='Series'):
    return {'id':identity,'type':kind,'title':{'russian':russian,'original':original},'year':year,'countries':[{'name':country}]}

class Feed(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.memory=doramas.Memory(Path(folder.name)/'names.sqlite');self.addCleanup(self.memory.close);doramas._quiet_until=0

    def test_only_scripted_live_action_of_the_six_countries(self):
        for good in (show(1),show(2,code='',webChannel={'name':'Netflix','country':None}),show(3,code='TW',language='Chinese')):self.assertTrue(doramas.wanted(good))
        for bad in (show(1,type='Reality'),show(2,code='US'),show(3,genres=['Anime']),show(4,code='',language='English')):self.assertFalse(doramas.wanted(bad))

    def test_the_same_name_country_and_year_bind_a_kinopoisk_series(self):
        with patch('metadata_catalog.get_json',return_value={'data':{'items':[entry(9,'Хороший кастинг','Good Casting'),entry(10,'Другой','Good Casting',kind='Film')]}}) as ask:
            self.assertEqual(doramas.kinobox(show(1),lambda s:None),{'kinopoisk':'9','ru':'Хороший кастинг','original':'Good Casting'})
        ask.assert_called_once()

    def test_another_spelling_needs_the_same_premiere_day(self):
        search={'data':{'items':[entry(9,'Хороший кастинг','Gutkaeseuting')]}}
        for card,expected in (({'movie':{'releaseDate':'2020-04-27'}},'9'),({'data':{'releaseDate':'2020-04-27'}},'9'),({'movie':{'releaseDate':'2020-05-20'}},None),({'data':{'releaseDate':None}},None)):
            with patch('metadata_catalog.get_json',side_effect=[search,card]):
                self.assertEqual(doramas.kinobox(show(1),lambda s:None).get('kinopoisk'),expected)

    def test_a_series_of_another_country_or_year_is_never_bound(self):
        for wrong in (entry(9,'Х','Good Casting',country='США'),entry(9,'Х','Good Casting',year=2015)):
            with patch('metadata_catalog.get_json',return_value={'data':{'items':[wrong]}}):self.assertEqual(doramas.kinobox(show(1),lambda s:None),{})

    def test_kinobox_is_asked_once_and_left_alone_after_a_refusal(self):
        with patch.object(doramas,'wikidata',return_value={}),patch.object(doramas,'kinobox',return_value={'kinopoisk':'9','ru':'Хороший кастинг','original':''}) as ask:
            for _ in range(2):facts=doramas.complete([show(1)],self.memory,lambda s:None)
        ask.assert_called_once();self.assertEqual(facts['1']['ru'],'Хороший кастинг')
        with patch.object(doramas,'wikidata',return_value={}),patch.object(doramas,'kinobox',side_effect=SourceError('429')) as ask:
            doramas.complete([show(2),show(3)],self.memory,lambda s:None)
        ask.assert_called_once();self.assertIsNone(self.memory.read(show(2),0))

    def test_a_walk_goes_slice_by_slice_and_ends(self):
        sheets={0:tuple(show(n) for n in range(1,11)),1:(),2:(show(600),),3:None}
        with patch.object(doramas,'sheet',side_effect=sheets.get),patch.object(doramas,'complete',return_value={}):
            seen,cursor=[],{}
            for _ in range(9):
                answer=doramas.catalogue(cursor,memory=self.memory);seen+=[row['providerId'] for row in answer['rows']];cursor=answer['next']
                if cursor is None:break
        self.assertEqual(seen,[str(n) for n in range(1,11)]+['600']);self.assertIsNone(cursor)

    def test_a_row_keeps_every_name_and_plain_text(self):
        row=doramas.row(show(1),{'ru':'Хороший кастинг','kinopoisk':'9','original':'Gutkaeseuting'})
        self.assertEqual((row['title'],row['titles']['en'],row['description'],row['status']),('Хороший кастинг','Good Casting','Agents & spies.','released'))
        self.assertEqual(row['ids'],{'imdb':'tt0000001','kinopoisk':'9'});self.assertIn('Gutkaeseuting',row['aliases'])

    def test_a_rate_limit_is_reported_and_a_missing_page_ends(self):
        reply=lambda code:type('Reply',(),{'status_code':code,'raise_for_status':lambda self:None,'json':lambda self:[]})()
        doramas._sheet.cache_clear()
        with patch.object(doramas.requests,'get',return_value=reply(404)):self.assertIsNone(doramas.sheet(990))
        with patch.object(doramas.requests,'get',return_value=reply(429)):
            with self.assertRaises(SourceRateLimitError):doramas.sheet(991)

class Section(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        american={**doramas.row(show(5,name='Office'),{}),'tags':['США']}
        cartoon={**doramas.row(show(6,name='Cartoon'),{}),'genres':['мультфильм']}
        rows=[doramas.row(show(1),{'ru':'Хороший кастинг'}),doramas.row(show(2,name='Prism',code='CN',genres=['Comedy']),{}),american,cartoon]
        self.assertEqual(content_catalog.ingest(self.db,rows),4)
    def names(self,**query):return {row['titles']['en'] for row in content_catalog.browse(self.db,kind='tv',**query)['items']}

    def test_the_section_shows_doramas_only_and_series_stay_whole(self):
        self.assertEqual(self.names(section='dorama'),{'Good Casting','Prism'});self.assertEqual(len(self.names()),4)
        self.assertEqual(content_catalog.browse(self.db,kind='tv',section='dorama')['total'],2)

    def test_the_section_combines_with_search_and_genres(self):
        self.assertEqual(self.names(section='dorama',q='кастинг'),{'Good Casting'})
        self.assertEqual(self.names(section='dorama',genre='Комедия'),{'Prism'})

    def test_other_kinds_and_unknown_sections_are_empty(self):
        for query in ({'kind':'movie','section':'dorama'},{'kind':'tv','section':'x'}):self.assertEqual(content_catalog.browse(self.db,**query)['total'],0)

    def test_rows_indexed_before_the_section_are_marked_once(self):
        self.db.execute("DELETE FROM content_tags WHERE category='sections'");self.db.execute("DELETE FROM content_work_tags WHERE category='sections'")
        self.db.execute("DELETE FROM content_catalog_state WHERE name='sections'")
        self.assertEqual(self.names(section='dorama'),{'Good Casting','Prism'})

    def test_the_marker_never_appears_among_tags(self):
        row=content_catalog.browse(self.db,kind='tv',section='dorama')['items'][0]
        self.assertEqual(row['sections'],['dorama']);self.assertNotIn('dorama',[str(tag).casefold() for tag in row['tags']])

if __name__=='__main__':unittest.main()
