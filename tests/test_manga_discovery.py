"""Real SQLite/queue/auth tests; upstream manga provider responses are fixtures."""
import json,os,sys,tempfile,threading,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import manga_discovery as discovery
from source_parser import SourceError, SourceRateLimitError

SOURCES=[{'id':str(i+1),'name':'Fixture '+str(i+1),'lang':['ru','en','ja','ko'][i%4],'baseUrl':'https://source.example','isNsfw':False} for i in range(16)]
ENV={'PUBLIC_URL':'https://media.example','SUWAYOMI_URL':'http://suwayomi:4567','SUWAYOMI_AUTH_FILE':'/private/auth'}

def fixture(source,query):return [discovery.result_row(source,{'id':int(source['id']),'title':'One Piece '+source['id'],'url':'/manga/'+source['id']})]
def wait_done(manager,owner,identity):
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        value=manager.status(owner,identity)
        if value['state']!='running':return value
        time.sleep(.01)
    raise AssertionError('Discovery job did not finish')

def setUpModule():
    # Fixture sources use small numbers that real sources (MangaHere, ReadManga) own.
    import manga_native_sources
    rest = {key: value for key, value in manga_native_sources.ADAPTERS.items() if len(key) > 3}
    hidden = patch.object(manga_native_sources, "ADAPTERS", rest)
    hidden.start()
    unittest.addModuleCleanup(hidden.stop)


class NativeSourceFallbackTests(unittest.TestCase):
    def test_indexed_title_is_available_before_worker_fetch_and_conflicting_year_is_ignored(self):
        from manga_catalog_index import upsert
        work={'kind':'manga','title':'Лунная дорога','aliases':['Moon Road'],'year':2020}
        source={**SOURCES[0],'name':'Fixture'}
        with tempfile.TemporaryDirectory() as directory,patch.object(discovery,'installed_sources',return_value=[source]):
            manager=discovery.Discovery(directory,start_workers=False)
            try:
                with manager.db:
                    upsert(manager.db,[{**work,'id':'valid','provider':'fixture','url':'https://source.example/new','language':'ru'},
                                       {**work,'id':'other','provider':'fixture','url':'https://source.example/other','language':'ru','year':1999}],
                           source_id=source['id'])
                result=manager.start('owner','Moon Road','ru',title=work)
                self.assertEqual([row['id'] for row in result['results']],['valid'])
                self.assertEqual(result['progress']['completed'],0)
                # A status poll can read the committed search snapshot while
                # a different thread owns the catalogue writer lock.
                with manager.lock:
                    hits=[]
                    poller=threading.Thread(target=lambda:hits.extend(manager.status('owner',result['id'])['results']),daemon=True)
                    poller.start()
                    poller.join(2)
                    self.assertEqual([row['id'] for row in hits],['valid'])
            finally:
                manager.close()

    def test_source_search_keeps_punctuation_variants_without_accepting_unrelated_hits(self):
        source={'id':'2','name':'Fixture','lang':'en','baseUrl':'https://source.example'}
        rows=[{'id':1,'title':'Moon-Road','url':'/moon-road'},{'id':2,'title':'Moon Lake','url':'/moon-lake'}]
        with patch.object(discovery.bridge,'Client') as client,patch.dict(os.environ,ENV):
            client.return_value.get.return_value={'mangaList':rows}
            values=discovery.search_source(source,'Moon Road')
        self.assertEqual([r['title'] for r in values],['Moon-Road'])
    def test_verified_english_title_retains_russian_lib_result_for_frontend(self):
        selected={'kind':'manga','title':'Moon Road','year':2020}
        source={'id':'1','name':'MangaLib','lang':'ru','_title':selected}
        native={'title':'Лунная дорога','kind':'manga','identityTitles':['Лунная дорога','lunnaya doroga'],'aliases':['Лунная дорога','Moon Road'],'year':2020,'language':'ru','url':'https://mangalib.me/ru/71--moon-road'}
        with patch('manga_catalog_adapters.lib_search',return_value=[native]):
            rows=discovery.search_source(source,'Moon Road')
        self.assertEqual(len(rows),1);self.assertIn('Moon Road',rows[0]['identityTitles'])
        with patch('manga_catalog_adapters.lib_search',return_value=[{**native,'year':1990}]):
            self.assertEqual(discovery.search_source(source,'Moon Road'),[])
        with patch('manga_catalog_adapters.lib_search',return_value=[{**native,'year':None}]):
            self.assertEqual(discovery.search_source({**source,'_title':{**selected,'year':None}},'Moon Road'),[])
    def test_language_query_budget_keeps_alternate_spellings_and_deduplicates_punctuation(self):
        names=['Moon Road','Лунная дорога','ЛУННАЯ-ДОРОГА','Лунный путь','Дорога Луны','余分な名前']
        terms=discovery.language_queries(names,'ru')
        self.assertEqual(terms,['Лунная дорога','Лунный путь','Дорога Луны','Moon Road'])
    def test_mangadex_edge_failure_falls_back_to_the_installed_source(self):
        source={'id':'2','name':'MangaDex','lang':'ru','baseUrl':'https://mangadex.org'}
        with patch.dict(os.environ,ENV),patch.object(discovery,'native_search_source',side_effect=SourceError('edge challenge')),patch.object(discovery.bridge,'Client') as client:
            client.return_value.get.return_value={'mangaList':[{'id':8,'title':'Скала Кэн','url':'/title/fixture'}]}
            result=discovery.search_source(source,'Скала Кэн')
        self.assertEqual([(row['providerName'],row['sourceId']) for row in result],[('MangaDex','2')])
    def test_language_filter_upgrade_discards_only_old_mangaball_search_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            manager=discovery.Discovery(directory,start_workers=False)
            with manager.db:
                for sid,name in [('1','Manga Ball'),('2','Other')]:
                    manager.db.execute('INSERT INTO titles VALUES(?,?,?,?,?,?)',(sid,sid,'ja','lodoss',json.dumps({'providerName':name}),time.time()))
                    manager.db.execute('INSERT INTO query_cache VALUES(?,?,?,?)',('lodoss',sid,'[]',time.time()+900))
                manager.db.execute('PRAGMA user_version=1')
            manager.close();manager=discovery.Discovery(directory,start_workers=False)
            self.assertEqual([r[0] for r in manager.db.execute('SELECT source_id FROM titles')],['2'])
            self.assertEqual([r[0] for r in manager.db.execute('SELECT source_id FROM query_cache')],['2'])
            manager.close()
    def test_mangaball_search_excludes_languages_without_published_chapters(self):
        source={'id':'1','name':'Manga Ball','lang':'ja','baseUrl':'https://mangaball.com'}
        with patch.dict(os.environ,ENV),patch.object(discovery.bridge,'Client') as client,patch.object(discovery.bridge,'mangaball_languages',return_value={'en'}):
            client.return_value.get.return_value={'mangaList':[{'id':8,'title':'Lodoss','url':'/title-detail/685183da0b95030249822109'}]}
            self.assertEqual(discovery.search_source(source,'Lodoss'),[])
            self.assertEqual(len(discovery.search_source({**source,'lang':'en'},'Lodoss')),1)

    def test_upgrade_expires_only_ambiguous_legacy_mangalib_public_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            manager=discovery.Discovery(directory,start_workers=False)
            with manager.db:
                manager.db.execute('INSERT INTO titles VALUES(?,?,?,?,?,?)',('legacy-lib','1','ru','naruto',json.dumps({'provider':'mangalib'}),time.time()))
                for sid in ['1','2']:manager.db.execute('INSERT INTO query_cache VALUES(?,?,?,?)',('naruto',sid,'[]',time.time()+900))
                manager.db.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)',('old-job','owner','signature','naruto','ru','done',time.time(),time.time(),time.time()+900,time.time()))
                manager.db.execute('INSERT INTO work VALUES(?,?,?,?,?,?)',('old-job','1','{}','done','[]',1))
                manager.db.execute('PRAGMA user_version=0')
            manager.close();manager=discovery.Discovery(directory,start_workers=False)
            self.assertEqual(manager.db.execute('SELECT count(*) FROM titles').fetchone()[0],0)
            self.assertEqual([r[0] for r in manager.db.execute('SELECT source_id FROM query_cache')],['2'])
            self.assertEqual(manager.db.execute("SELECT state FROM jobs WHERE id='old-job'").fetchone()[0],'interrupted')
            manager.close()
    def test_mangalib_extension_failure_keeps_source_selectable_through_its_public_api(self):
        source={'id':'6111047689498497237','name':'MangaLib','lang':'ru'}
        native={'title':'Наруто','aliases':['Naruto'],'kind':'manga','url':'https://mangalib.me/ru/195--naruto','language':'ru'}
        with patch.object(discovery.bridge,'Client') as client,patch('manga_catalog_adapters.lib_search',return_value=[native]):
            client.return_value.get.side_effect=SourceError('CEF initialization failed')
            first=discovery.search_source(source,'Наруто');second=discovery.search_source(source,'Naruto')
            self.assertEqual(first[0]['id'],second[0]['id']);self.assertEqual(first[0]['sourceId'],source['id'])
            self.assertEqual(first[0]['url'],native['url']);self.assertEqual(first[0]['aliases'],['Naruto'])
            self.assertEqual(first[0]['providerName'],'MangaLib');self.assertTrue(first[0]['sourceOnly'])
        with patch.object(discovery.bridge,'Client') as client,patch('manga_catalog_adapters.lib_search') as other:
            client.return_value.get.side_effect=SourceError('Other source failed')
            with self.assertRaises(SourceError):discovery.search_source({**source,'name':'Other'},'Наруто')
            other.assert_not_called()

    def test_dex_only_russian_query_resolves_official_alias_without_changing_provider(self):
        source={'id':'2','name':'MangaDex','lang':'en'}
        identity={'title':'Белый Кит','kind':'manga','identityTitles':['Белый Кит','mobidig'],'aliases':['Белый Кит','Moby Dick'],'year':2023}
        candidate={'provider':'mangadex','title':'Moby Dick','aliases':['Moby Dick','모비딕'],'kind':'manga','year':2023,'url':'https://mangadex.org/title/fixture?lang=en','language':'en'}
        with patch('manga_catalog_adapters.dex_search',side_effect=lambda q,*a:[candidate] if q=='Moby Dick' else []),patch('manga_catalog_adapters.lib_search',return_value=[identity]):
            rows=discovery.search_source(source,'Белый кит')
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['provider'],'mangadex');self.assertIn('Белый Кит',rows[0]['aliases'])
    def test_explicit_upstream_aliases_are_kept_but_unrelated_popular_hits_are_rejected(self):
        source={'id':'2','name':'Fixture','lang':'ru','baseUrl':'https://source.example'}
        rows=[{'id':1,'title':'Белый Кит','url':'/whale','description':'**Альтернативные названия**:\n- Moby Dick\n- 모비딕'},{'id':2,'title':'Unrelated Popular Title','url':'/other'}]
        with patch.object(discovery.bridge,'Client') as client,patch.dict(os.environ,ENV):
            client.return_value.get.return_value={'mangaList':rows};result=discovery.search_source(source,'Белый кит')
        self.assertEqual(len(result),1);self.assertIn('모비딕',result[0]['aliases'])

    def test_failed_extension_uses_only_its_own_existing_html_adapter(self):
        source={'id':'2','name':'MangaBuff','lang':'ru','baseUrl':'https://mangabuff.ru'}
        page='<div class="cards__item"><a href="/manga/demo"><span class="cards__name">Белый Кит</span></a></div>'
        with patch.object(discovery.bridge,'Client') as client,patch('source_parser.PublicHttp') as http:
            client.return_value.get.side_effect=SourceError('HTTP 500')
            http.return_value.document.return_value=(page,'https://mangabuff.ru/search?q=whale',{})
            rows=discovery.search_source(source,'Белый кит')
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['provider'],'mangabuff');self.assertEqual(rows[0]['url'],'https://mangabuff.ru/manga/demo');self.assertEqual(rows[0]['sourceId'],'2')

class MangaDiscoveryTests(unittest.TestCase):
 def setUp(self):
    self.directory=tempfile.TemporaryDirectory();self.env=patch.dict(os.environ,ENV);self.env.start();self.sources=patch.object(discovery,'installed_sources',return_value=SOURCES);self.sources.start();self.managers=[]
 def tearDown(self):
    for manager in self.managers:manager.close()
    self.sources.stop();self.env.stop();self.directory.cleanup()
 def manager(self,**options):
    manager=discovery.Discovery(self.directory.name,**options);self.managers.append(manager);return manager
 def test_native_and_extension_jobs_have_independent_lanes(self):
    sources=[{**SOURCES[0],'name':'MangaDex'},{**SOURCES[1],'baseUrl':'https://second.example'}]
    started=threading.Event()
    calls=[]
    def fetch(source,query):
        calls.append((source['id'],bool(source.get('_bridgeFallback'))))
        if source['id']=='1' and not source.get('_bridgeFallback'):
            if not started.wait(3):raise AssertionError('The extension lane did not start')
            raise discovery.BridgeFallback()
        if source['id']=='2':started.set()
        return []
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=2,bridge_workers=1)
        result=wait_done(manager,'A',manager.start('A','Moon Road')['id'])
    self.assertCountEqual(calls,[('1',False),('2',False),('1',True)])
    self.assertEqual(result['progress']['completed'],2)

 def test_title_search_reuses_same_profile_across_language_tabs(self):
    calls=[]
    selected={'kind':'manga','title':'Moon Road','year':2020}
    def fetch(source,query):
        calls.append(source['id'])
        return [{'id':'1:moon','sourceId':'1','title':'Moon Road','aliases':['Лунная дорога'],
                 'kind':'manga','language':'ru','year':2020,'url':'https://source.example/moon'}]
    with patch.object(discovery,'installed_sources',return_value=SOURCES[:1]):
        manager=self.manager(fetch=fetch,workers=1)
        wait_done(manager,'A',manager.start('A','Moon Road','all',title=selected)['id'])
        russian=wait_done(manager,'A',manager.start('A','Moon Road','ru',title=selected)['id'])
    self.assertEqual(calls,['1'])
    self.assertEqual(russian['progress']['cached'],1)

 def test_empty_live_search_keeps_an_exact_indexed_edition(self):
    from manga_catalog_index import upsert
    title={'kind':'manga','title':'Moon Road','year':2020}
    source=SOURCES[0]
    with patch.object(discovery,'installed_sources',return_value=[source]):
        manager=self.manager(fetch=lambda *args:[],workers=1)
        with manager.lock,manager.db:
            upsert(manager.db,[{**title,'id':'local-edition','provider':'fixture','url':'https://source.example/moon','language':'ru'}],
                   source_id=source['id'])
        result=wait_done(manager,'A',manager.start('A','Moon Road','ru',title=title)['id'])
    self.assertEqual([row['id'] for row in result['results']],['local-edition'])
    self.assertTrue(result['results'][0]['stale'])
    self.assertEqual(manager.db.execute('SELECT results FROM query_cache').fetchone()[0],'[]')

 def test_empty_cached_search_keeps_verified_past_match_by_alias(self):
    title={'kind':'manga','title':'Moon Road','year':2020}
    source=SOURCES[0]
    historical={**title,'id':'translated','title':'Лунная дорога','aliases':['Moon Road'],'language':'ru',
                'url':'https://source.example/moon','sourceId':source['id']}
    with patch.object(discovery,'installed_sources',return_value=[source]):
        manager=self.manager(fetch=lambda *args:[],workers=1)
        with manager.lock,manager.db:
            manager.db.execute('INSERT INTO titles VALUES(?,?,?,?,?,?)',
                               ('translated',source['id'],'ru','moon road',json.dumps(historical),time.time()))
        first=wait_done(manager,'A',manager.start('A','Moon Road','all',title=title)['id'])
        second=wait_done(manager,'A',manager.start('A','Moon Road','ru',title=title)['id'])
    self.assertEqual([row['id'] for row in first['results']],['translated'])
    self.assertEqual([row['id'] for row in second['results']],['translated'])
    self.assertEqual(second['progress']['cached'],1)

 def test_source_retry_after_applies_even_on_explicit_refresh(self):
    def fetch(source,query):raise SourceRateLimitError(120)
    with patch.object(discovery,'installed_sources',return_value=SOURCES[:1]):
        manager=self.manager(fetch=fetch,workers=1)
        first=wait_done(manager,'A',manager.start('A','Moon Road')['id'])
        second=wait_done(manager,'A',manager.start('A','Moon Road','ru',['1'],refresh=True)['id'])
    self.assertEqual(first['providers'][0]['code'],'rate-limit')
    self.assertEqual(second['providers'][0]['reason'],'rate-limit')
    self.assertEqual(second['providers'][0]['state'],'skipped')
 def test_english_alias_from_a_multilingual_catalog_reaches_russian_sources(self):
    sources=[{'id':'1','name':'MangaDex','lang':'en'},{'id':'2','name':'Russian Catalogue','lang':'ru'}];seen=[]
    def fetch(source,query):
        seen.append((source['id'],source.get('_queries',[query])))
        if source['id']=='1':return [{'id':'english','sourceId':'1','kind':'manga','title':'Лунная дорога','aliases':['Moon Road','Лунная дорога'],'language':'en','year':2020}]
        return [{'id':'russian','sourceId':'2','kind':'manga','title':'Лунная дорога','aliases':['Лунная дорога'],'language':'ru'}] if 'Лунная дорога' in source.get('_queries',[]) else []
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=1);result=wait_done(manager,'A',manager.start('A','Moon Road')['id'])
    self.assertEqual({r['id'] for r in result['results']},{'english','russian'})
    self.assertTrue(any(sid=='2' and terms[0]=='Лунная дорога' for sid,terms in seen))
 def test_selected_title_learns_verified_aliases_without_losing_identity(self):
    sources=[{'id':'1','name':'MangaDex','lang':'en'},{'id':'2','name':'Russian Catalogue','lang':'ru'}];seen=[]
    selected={'kind':'manga','title':'Moon Road','year':2020,'ids':{'mal':'71'}}
    def fetch(source,query):
        seen.append(source)
        if source['id']=='1':return [{'id':'english','sourceId':'1','kind':'manga','title':'Moon Road','aliases':['Moon Road','Лунная дорога'],'language':'en','year':2020}]
        return [{'id':'russian','sourceId':'2','kind':'manga','title':'Лунная дорога','language':'ru'}] if 'Лунная дорога' in source.get('_queries',[]) else []
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=1);result=wait_done(manager,'A',manager.start('A','Moon Road',title=selected)['id'])
    self.assertEqual({r['id'] for r in result['results']},{'english','russian'})
    russian=next(s for s in seen if s['id']=='2' and 'Лунная дорога' in s.get('_queries',[]))
    self.assertEqual(russian['_title']['ids'],{'mal':'71'});self.assertEqual(russian['_title']['year'],2020)
    self.assertEqual(russian['_title']['title'],'Moon Road')
 def test_cached_multilingual_hit_still_expands_a_different_language_search(self):
    sources=[{'id':'1','name':'MangaDex','lang':'en'},{'id':'2','name':'Russian Catalogue','lang':'ru'}];seen=[]
    def fetch(source,query):
        seen.append(source['id'])
        if source['id']=='1':return [{'id':'english','sourceId':'1','kind':'manga','title':'Moon Road','aliases':['Moon Road','Лунная дорога'],'language':'en'}]
        return [{'id':'russian','sourceId':'2','kind':'manga','title':'Лунная дорога','language':'ru'}] if 'Лунная дорога' in source.get('_queries',[]) else []
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=1);wait_done(manager,'A',manager.start('A','Moon Road','en')['id'])
        seen.clear();result=wait_done(manager,'A',manager.start('A','Moon Road','all')['id'])
    self.assertEqual({r['id'] for r in result['results']},{'english','russian'});self.assertNotIn('1',seen)
 def test_conflicting_year_does_not_supply_aliases_to_selected_title(self):
    selected={'kind':'manga','title':'Moon Road','year':2020}
    source={'id':'1','name':'English Catalogue','lang':'en'};other={'id':'2','name':'Russian Catalogue','lang':'ru'}
    with patch.object(discovery,'installed_sources',return_value=[source,other]):
        manager=self.manager(start_workers=False);job=manager.start('A','Moon Road',title=selected)
        with manager.condition,manager.db:
            manager._expand_aliases(job['id'],'Moon Road',[{'kind':'manga','title':'Moon Road','aliases':['Moon Road','Чужая история'],'year':1990}])
        work=manager.db.execute('SELECT source FROM work WHERE job=? AND source_id=?',(job['id'],'2')).fetchone()
    self.assertNotIn('Чужая история',json.loads(work[0]).get('_queries',[]))
 def test_running_source_finishes_old_query_then_retries_new_alias(self):
    sources=[{'id':'1','name':'English Catalogue','lang':'en'},{'id':'2','name':'Russian Catalogue','lang':'ru'}]
    russian_started=threading.Event();aliases_added=threading.Event();seen=[]
    def fetch(source,query):
        terms=source.get('_queries',[query]);seen.append((source['id'],terms))
        if source['id']=='1':
            self.assertTrue(russian_started.wait(3))
            return [{'id':'english','sourceId':'1','kind':'manga','title':'Moon Road','aliases':['Moon Road','Лунная дорога'],'language':'en'}]
        if 'Лунная дорога' not in terms:
            russian_started.set();self.assertTrue(aliases_added.wait(3));return []
        return [{'id':'russian','sourceId':'2','kind':'manga','title':'Лунная дорога','language':'ru'}]
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=2)
        expand=manager._expand_aliases
        def notify(*args):
            expand(*args)
            if any(value.get('id')=='english' for value in args[2]):aliases_added.set()
        manager._expand_aliases=notify
        result=wait_done(manager,'A',manager.start('A','Moon Road',title={'kind':'manga','title':'Moon Road'})['id'])
    self.assertEqual({r['id'] for r in result['results']},{'english','russian'})
    self.assertEqual(sum(sid=='2' for sid,terms in seen),2)
 def test_discovery_reports_browser_checks_and_ignores_unsupported_languages(self):
    sources=[{'id':str(i),'name':'Fixture '+str(i),'lang':'ru'} for i in range(1,4)]
    def fetch(source,_):
        if source['id']=='1':raise discovery.bridge.bridge_error(500,'cloudflare bypass currently disabled')
        if source['id']=='2':raise discovery.bridge.bridge_error(400,'please enter a valid cubari url')
        return []
    with patch.object(discovery,'installed_sources',return_value=[*sources,{'id':'4','name':'Other language','lang':'ar'},{'id':'5','name':'Unspecified','lang':'all'}]):
        manager=self.manager(fetch=fetch);job=manager.start('A','Наруто');result=wait_done(manager,'A',job['id'])
    self.assertEqual(result['progress']['failed'],1)
    self.assertEqual(result['progress']['completed'],3)
    self.assertEqual([(r['state'],r.get('code')) for r in result['providers']],[('unavailable','challenge'),('skipped','link-required'),('done',None)])
 def test_found_title_aliases_requeue_empty_english_source_and_remain_indexed(self):
    sources=[{'id':'1','name':'HentaiLib','lang':'ru'},{'id':'2','name':'MangaDex','lang':'en'}];seen=[]
    def fetch(source,query):
        seen.append((source['id'],source.get('_queries',[query])))
        if source['id']=='1':return [{'id':'native-lib','sourceId':'1','kind':'manga','title':'Белый Кит','identityTitles':['Белый Кит'],'aliases':['Белый Кит','Moby Dick','모비딕'],'language':'ru','year':2023}]
        return [{'id':'native-dex','sourceId':'2','kind':'manga','title':'Moby Dick','aliases':['Moby Dick','Белый Кит'],'language':'en'}] if 'Moby Dick' in source.get('_queries',[]) else []
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=1);job=manager.start('A','Белый кит');result=wait_done(manager,'A',job['id'])
    self.assertEqual({r['id'] for r in result['results']},{'native-lib','native-dex'});self.assertIn(('2',['Moby Dick']),seen)
    self.assertTrue(manager._indexed('moby dick','1'))

 def test_global_queue_reaches_every_source_with_four_shared_workers_and_partial_results(self):
    gate=threading.Event();lock=threading.Lock();active=peak=0;contacted=[]
    def fetch(source,query):
        nonlocal active,peak
        with lock:active+=1;peak=max(peak,active);contacted.append(source['id'])
        if source['id']!='2':gate.wait(3)
        with lock:active-=1
        return fixture(source,query)
    manager=self.manager(fetch=fetch)
    value=manager.start('A','One P')
    deadline=time.monotonic()+2
    while time.monotonic()<deadline:
        value=manager.status('A',value['id'])
        if value['results']:break
        time.sleep(.01)
    self.assertEqual(value['state'],'running');self.assertGreater(len(value['results']),0);self.assertLess(value['progress']['completed'],16)
    second=manager.start('B','Piece')
    self.assertEqual(len(manager.threads),4);gate.set()
    value=wait_done(manager,'A',value['id']);wait_done(manager,'B',second['id'])
    self.assertEqual(value['progress']['completed'],16);self.assertEqual(len(value['results']),16);self.assertLessEqual(peak,4);self.assertEqual(set(contacted),{s['id'] for s in SOURCES})
 def test_query_script_prioritizes_matching_language_without_excluding_other_sources(self):
    manager=self.manager(fetch=fixture,start_workers=False)
    for owner,query,language in [('A','Наруто','ru'),('B','ナルト','ja'),('C','나루토','ko'),('D','Naruto','en')]:
        value=manager.start(owner,query)
        queued=manager.db.execute('SELECT source_id FROM work WHERE job=? ORDER BY rowid',(value['id'],)).fetchall()
        by_id={s['id']:s for s in SOURCES}
        self.assertEqual([by_id[r[0]]['lang'] for r in queued[:4]],[language]*4)
        self.assertEqual(len(queued),len(SOURCES))
 def test_migrated_source_leads_its_language_and_retries_after_old_route_failure(self):
    sources=[{'id':'1','name':'A source','lang':'en'},{'id':'2','name':'Z source','lang':'en'}]
    migrated=set()
    with patch.object(discovery,'installed_sources',return_value=sources), \
         patch('manga_native_sources.for_source',side_effect=lambda source: str(source['id']) in migrated):
        manager=self.manager(fetch=fixture,start_workers=False,clock=lambda:1000.)
        first=manager.start('A','One Piece')
        manager.cancel('A',first['id'])
        for source in sources:
            for _ in range(2):
                manager._reachability(source,source['id'],False,{'code':'network','message':'timeout'},1000.)
            manager.db.execute('INSERT INTO query_cache VALUES(?,?,?,?)',
                               (manager._cache_key('older request',source),source['id'],'[]',1500.))
        migrated.add('2')
        current=manager.start('A','One Piece')
        rows=manager.db.execute('SELECT source_id,state FROM work WHERE job=? ORDER BY rowid',(current['id'],)).fetchall()
        self.assertEqual([tuple(row) for row in rows],[('2','queued'),('1','skipped')])
        self.assertEqual([row[0] for row in manager.db.execute('SELECT source_id FROM query_cache')],['1'])
 def test_selected_sources_are_installed_validated_and_raw_query_is_not_exact_title_matched(self):
    calls=[]
    def fetch(source,query):calls.append((source['id'],query));return fixture(source,query)
    manager=self.manager(fetch=fetch)
    value=wait_done(manager,'A',manager.start('A','  One   P  ','en',['2','6'])['id'])
    self.assertEqual(value['progress']['total'],2);self.assertEqual({sid for sid,q in calls},{'2','6'});self.assertTrue(all(q=='One P' for sid,q in calls));self.assertEqual(len(value['results']),2)
    for ids in [[],['999'],['../../secret'],['2?url=evil']]:
        with self.assertRaises(ValueError):manager.start('A','query','all',ids)
    with self.assertRaises(ValueError):manager.start('A','one\nquery')
    with self.assertRaises(discovery.SearchMissing):manager.status('B',value['id'])
    with self.assertRaises(discovery.SearchMissing):manager.cancel('B',value['id'])
 def test_cache_survives_restart_and_ttl_refresh_seeds_metadata_without_hiding_provider_work(self):
    now=[1000.];calls=[]
    def fetch(source,query):calls.append(source['id']);return fixture(source,query)
    manager=self.manager(fetch=fetch,clock=lambda:now[0],cache_ttl=10)
    first=wait_done(manager,'A',manager.start('A','One Piece','all',['1'])['id']);manager.close();self.managers.remove(manager)
    manager=self.manager(fetch=fetch,clock=lambda:now[0],cache_ttl=10)
    cached=manager.start('B','ONE PIECE','all',['1'])
    self.assertEqual(cached['state'],'done');self.assertEqual(cached['progress']['cached'],1);self.assertEqual(calls,['1'])
    self.assertEqual(manager.start('B','one piece','all',['1'])['id'],cached['id'])
    refreshed=wait_done(manager,'B',manager.start('B','one piece','all',['1'],refresh=True)['id'])
    self.assertNotEqual(refreshed['id'],cached['id']);self.assertEqual(calls,['1','1'])
    now[0]+=11
    gate=threading.Event();manager.fetch=lambda s,q:(gate.wait(2) or True) and fixture(s,q)
    fresh=manager.start('A','One Piece','all',['1']);self.assertEqual(fresh['state'],'running');self.assertEqual(fresh['progress']['cached'],0);self.assertEqual(len(fresh['results']),1)
    gate.set();wait_done(manager,'A',fresh['id'])
    self.assertTrue(Path(self.directory.name,'manga-discovery.sqlite').exists())
 def test_limits_cancellation_and_restart_do_not_launch_more_workers_or_leak_work(self):
    gate=threading.Event();calls=[]
    def fetch(s,q):calls.append(s['id']);gate.wait(3);return fixture(s,q)
    manager=self.manager(fetch=fetch,max_jobs=2,per_owner=1)
    first=manager.start('A','query one');self.assertEqual(manager.start('A','query one')['id'],first['id'])
    with self.assertRaises(discovery.SearchLimit):manager.start('A','query two')
    second=manager.start('B','query two')
    with self.assertRaises(discovery.SearchLimit):manager.start('C','query three')
    cancelled=manager.cancel('A',first['id']);self.assertEqual(cancelled['state'],'cancelled')
    gate.set();wait_done(manager,'B',second['id']);self.assertEqual(manager.status('A',first['id'])['state'],'cancelled')
    self.assertLessEqual(calls.count('1'),2)
 def test_repeated_search_failures_pause_a_source_with_reason_until_refresh(self):
    sources=[{'id':'1','name':'Walled','lang':'ru'},{'id':'2','name':'Open','lang':'ru'}];calls=[];fail={'1'};now=[1000.0]
    def fetch(source,query):
        calls.append(source['id'])
        if source['id'] in fail:raise discovery.bridge.bridge_error(403,'cloudflare challenge')
        return fixture(source,query)
    with patch.object(discovery,'installed_sources',return_value=sources):
        manager=self.manager(fetch=fetch,workers=1,cache_ttl=0,clock=lambda:now[0])
        for query in ('Первый','Второй'):wait_done(manager,'A',manager.start('A',query)['id']);now[0]+=1
        self.assertEqual(calls.count('1'),2)
        paused=wait_done(manager,'A',manager.start('A','Третий')['id'])
        self.assertEqual(calls.count('1'),2)  # not contacted while paused
        row={p['id']:p for p in paused['providers']}['1']
        self.assertEqual((row['state'],row['code'],row['failures']),('skipped','paused',2));self.assertIn('Повторить',row['message'])
        self.assertEqual(paused['progress']['completed'],2)
        # One failure alone never pauses; a refresh asks at once and success clears the pause.
        fail.clear();wait_done(manager,'A',manager.start('A','Третий',refresh=True)['id'])
        self.assertEqual(calls.count('1'),3);self.assertEqual(manager.reachability(),[])
        fail.add('1');now[0]+=1;wait_done(manager,'A',manager.start('A','Четвёртый')['id'])
        self.assertEqual(manager.reachability()[0]['skip_until'],0)
 def test_upstream_failures_are_reported_separately_and_queries_are_sql_parameters(self):
    def fetch(s,q):
        if s['id']=='2':raise SourceError('secret upstream details')
        return fixture(s,q)
    manager=self.manager(fetch=fetch)
    result=wait_done(manager,'A',manager.start('A',"x%' OR 1=1 --",'all',['1','2'])['id'])
    self.assertEqual(result['progress']['failed'],1);self.assertEqual(result['progress']['completed'],2)
    self.assertNotIn('secret',json.dumps(result));self.assertEqual(manager.db.execute('SELECT count(*) FROM jobs').fetchone()[0],1)
 def test_restart_marks_pending_job_interrupted_and_can_resume_with_fresh_job(self):
    manager=self.manager(fetch=fixture,start_workers=False)
    pending=manager.start('A','One Piece','all',['1','2'])
    self.assertEqual(pending['state'],'running');manager.close();self.managers.remove(manager)
    manager=self.manager(fetch=fixture)
    self.assertEqual(manager.status('A',pending['id'])['state'],'interrupted')
    resumed=wait_done(manager,'A',manager.start('A','One Piece','all',['1','2'])['id'])
    self.assertEqual(resumed['state'],'done');self.assertEqual(resumed['progress']['completed'],2)
 def test_multilingual_site_only_exposes_declared_supported_editions(self):
    multi={'id':'900','name':'Multilingual reader','lang':'all','baseUrl':'https://source.example','isNsfw':True}
    russian={**multi,'id':'901','lang':'ru'}
    with patch.object(discovery,'installed_sources',return_value=[*SOURCES,multi,russian]):
        self.assertNotIn('900',{s['id'] for s in discovery.source_list('all')['sources']})
        self.assertIn('901',{s['id'] for s in discovery.source_list('ru')['sources']})
        manager=self.manager(fetch=fixture)
        title={'kind':'manga','title':'One Piece','aliases':['ワンピース']}
        result=wait_done(manager,'A',manager.start('A','One Piece','all',['901'],title=title)['id'])
        self.assertEqual(result['progress']['completed'],1)
        self.assertEqual(result['results'][0]['language'],'ru')
        self.assertTrue(result['results'][0]['adult'])
 def test_source_list_and_result_metadata_never_expose_internal_image_targets(self):
    self.assertEqual(discovery.source_list('ja')['total'],4);self.assertEqual(len(discovery.source_list('all','Fixture 1')['sources']),8)
    row=discovery.result_row(SOURCES[0],{'id':1,'title':'候補の漫画','url':'/one','thumbnailUrl':'http://suwayomi:4567/private'})
    self.assertEqual(row['cover'],'');self.assertEqual(row['sourceUrl'],'https://source.example/one');self.assertEqual(row['sourceURL'],'https://media.example/__manga/suwayomi/m/1');self.assertTrue(row['sourceOnly'])
    self.assertIsNone(discovery.result_row(SOURCES[0],{'id':'bad','title':'text'}))
 def test_cancelled_job_does_not_contact_queued_sources(self):
    gate=threading.Event();started=threading.Event();calls=[];lock=threading.Lock()
    def fetch(s,q):
        with lock:
            calls.append(s['id'])
            if len(calls)==4:started.set()
        gate.wait(3);return fixture(s,q)
    manager=self.manager(fetch=fetch);value=manager.start('A','One Piece')
    self.assertTrue(started.wait(2));manager.cancel('A',value['id']);gate.set()
    manager.close();self.managers.remove(manager)
    self.assertEqual(len(calls),4)
 def test_provider_search_passes_raw_query_and_accepts_partial_title_candidates(self):
    with patch.object(discovery.bridge,'Client') as client:
        client.return_value.get.return_value={'mangaList':[{'id':8,'title':'One Piece: Adventure'}]}
        results=discovery.search_source(SOURCES[0],'One P')
        client.return_value.get.assert_called_once_with('/source/1/search',{'searchTerm':'One P','pageNum':1},timeout=12)
        self.assertEqual(results[0]['title'],'One Piece: Adventure');client.return_value.close.assert_called_once()

class MangaTitleDiscoveryTests(unittest.TestCase):
 def setUp(self):self.env=patch.dict(os.environ,ENV);self.env.start()
 def tearDown(self):self.env.stop()
 def test_chosen_title_uses_its_own_language_aliases_and_filters_other_titles(self):
  selected={'kind':'manga','title':'English title','titles':{'ru':'Русское название','ja':'日本語の題名','ko':'한국어 제목'}}
  with tempfile.TemporaryDirectory() as directory,patch.object(discovery,'installed_sources',return_value=SOURCES):
   manager=discovery.Discovery(directory,start_workers=False)
   try:
    job=manager.start('A','English title','all',title=selected)
    rows=manager.db.execute('SELECT source FROM work WHERE job=?',(job['id'],)).fetchall()
    by_lang={json.loads(r[0])['lang']:json.loads(r[0]) for r in rows}
    self.assertEqual(by_lang['ru']['_queries'][0],'Русское название');self.assertEqual(by_lang['ja']['_queries'][0],'日本語の題名');self.assertEqual(by_lang['ko']['_queries'][0],'한국어 제목')
    with patch.object(discovery.bridge,'Client') as client:
     client.return_value.get.return_value={'mangaList':[{'id':1,'title':'Русское название'},{'id':2,'title':'Different manga'}]}
     result=discovery.search_source(by_lang['ru'],'English title')
     self.assertEqual([v['title'] for v in result],['Русское название'])
   finally:manager.close()
 def test_failed_refresh_preserves_indexed_source_metadata(self):
  with tempfile.TemporaryDirectory() as directory,patch.object(discovery,'installed_sources',return_value=SOURCES):
   manager=discovery.Discovery(directory,fetch=fixture)
   try:
    first=wait_done(manager,'A',manager.start('A','One Piece','all',['1'])['id'])
    manager.fetch=lambda *a:(_ for _ in ()).throw(SourceError('temporarily unavailable'))
    refreshed=wait_done(manager,'A',manager.start('A','One Piece','all',['1'],refresh=True)['id'])
    self.assertEqual(refreshed['progress']['failed'],1);self.assertEqual(len(refreshed['results']),1);self.assertTrue(refreshed['results'][0]['stale'])
   finally:manager.close()

class MangaDiscoveryApiTests(unittest.TestCase):
 def test_routes_are_owner_isolated_and_expose_versioned_capability(self):
    import api
    from fastapi.testclient import TestClient
    client=TestClient(api.app)
    self.assertEqual(client.get('/discovery/manga/sources').status_code,401)
    with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,ENV),patch.object(discovery,'installed_sources',return_value=SOURCES),patch.object(api,'store',SimpleNamespace(key=b'x'*32,setting=lambda name:None)):
        manager=discovery.Discovery(directory,fetch=fixture)
        try:
            with patch.object(discovery,'manager',return_value=manager):
                auth=lambda name:{'Authorization':'Bearer '+api.session_token(name)}
                response=client.post('/discovery/manga/search',headers=auth('A'),json={'query':'One P','sourceIds':['1']})
                self.assertEqual(response.status_code,202);identity=response.json()['id']
                self.assertEqual(client.get('/discovery/manga/search/'+identity,headers=auth('B')).status_code,404)
                self.assertEqual(client.delete('/discovery/manga/search/'+identity,headers=auth('B')).status_code,404)
                self.assertEqual(client.delete('/discovery/manga/search/'+identity,headers=auth('A')).status_code,200)
                self.assertEqual(client.post('/discovery/manga/search',headers=auth('A'),json={'query':'abc','sourceIds':['999']}).status_code,422)
                health=client.get('/health').json();self.assertGreaterEqual(health['version'],46);self.assertTrue(health['progressiveTitleBackgrounds']);self.assertTrue(health['lyricsRelay']);self.assertTrue(health['animeDiscovery']);self.assertTrue(health['mangaGlobalDiscovery']);self.assertEqual(health['googleGatewayVersion'],5);self.assertEqual(health['googleParallelKeys'],6)
        finally:manager.close()

class VoiceSuggestionTests(unittest.TestCase):
 def test_autocomplete_uses_only_observed_unexpired_named_voices(self):
    import source_discovery as voices
    observed={'voices':[{'id':'real','name':'Реальная студия','kind':'voice','language':'ru','variants':[{'named':True,'sourceUrl':'https://source.example/title','providerName':'Source'}]},{'id':'sub','name':'Субтитры','kind':'subtitles','language':'ru','variants':[{'sourceUrl':'https://source.example'}]},{'id':'unnamed','name':'Без названия','kind':'voice','variants':[{'named':False,'sourceUrl':'https://source.example'}]}]}
    with patch.object(voices,'_cache',{'real':(time.monotonic()+30,observed),'expired':(0,{'voices':[{'id':'expired','name':'Expired'}]})}):
        response=voices.voice_suggestions('студ')
        self.assertEqual([v['id'] for v in response['voices']],['real']);self.assertTrue(response['observedOnly']);self.assertEqual(voices.voice_suggestions('fiction')['voices'],[])
