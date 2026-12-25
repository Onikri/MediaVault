import io,json,os,sys,tempfile,unittest,zipfile,sqlite3
from pathlib import Path
from contextlib import closing
from unittest.mock import patch,MagicMock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'server'))
import suwayomi_bridge as bridge
from source_parser import SourceError

ENV={'PUBLIC_URL':'https://media.example','SUWAYOMI_URL':'http://suwayomi:4567','SUWAYOMI_AUTH_FILE':'/private/auth'}
def setUpModule():
    # Fixture sources use small numbers that real sources (MangaHere, ReadManga) own.
    import manga_native_sources
    rest = {key: value for key, value in manga_native_sources.ADAPTERS.items() if len(key) > 3}
    hidden = patch.object(manga_native_sources, "ADAPTERS", rest)
    hidden.start()
    unittest.addModuleCleanup(hidden.stop)


class BridgeTests(unittest.TestCase):
    def test_unnumbered_comic_issues_remain_readable_at_their_source_indices(self):
        class Fake:
            def close(self):pass
            def get(self,path,*args,**kwargs):
                if path=='/manga/8':return {'title':'Garden Comics 006','source':{'id':'123','name':'Fixture Comics','lang':'en','baseUrl':'https://fixture.example'}}
                if path=='/manga/8/chapters':return [{'index':3,'chapterNumber':-1,'name':'Read issue'},{'index':4,'chapterNumber':None,'name':'Supplement'},{'index':5,'chapterNumber':0,'name':'Prologue'},{'index':6,'chapterNumber':12.5,'name':'Extra'}]
                if path=='/manga/8/chapter/3':return {'pageCount':68}
                raise AssertionError(path)
        with patch.object(bridge,'Client',Fake):
            title=bridge.inspect(bridge.reference(8))
            issue=bridge.inspect(bridge.reference(8,3))
        self.assertEqual({e['url'].split('/')[-1]:e['number'] for e in title['episodes']},{'3':3,'4':4,'5':0,'6':12.5})
        self.assertEqual(next(e['title'] for e in title['episodes'] if e['number']==3),'Read issue')
        self.assertEqual(len(issue['pages']),68)
        self.assertTrue(issue['pages'][0].endswith('/m/8/c/3/p/0'))

    def test_inspection_retains_explicit_alternative_titles_used_by_source_search(self):
        class Fake:
            def close(self):pass
            def get(self,path,*a,**kw):
                if path=='/manga/8':return {'title':'Лунная дорога','realUrl':'https://source.example/road','description':'**Альтернативные названия**:\n- Moon Road\n- 달의 길\n\nОписание','source':{'id':'2','name':'Fixture','lang':'ru','baseUrl':'https://source.example'}}
                if path=='/manga/8/chapters':return [{'index':1,'chapterNumber':1,'name':'Глава 1'}]
                raise AssertionError(path)
        with patch.object(bridge,'Client',Fake):
            result=bridge.inspect(bridge.reference(8))
        self.assertEqual(result['aliases'],['Лунная дорога','Moon Road','달의 길'])
    def setUp(self):self.env=patch.dict(os.environ,ENV);self.env.start();bridge._cache.clear()
    def tearDown(self):self.env.stop();bridge._cache.clear()
    def test_native_html_reader_recovers_same_saved_title_and_chapter(self):
        client=MagicMock();source={'id':'2','name':'MangaPill','lang':'en','baseUrl':'https://mangapill.com'}
        data={'realUrl':'https://mangapill.com/manga/1/naruto'}
        self.assertEqual(bridge.native_reader_url(client,data,source,8),'https://mangapill.com/manga/1/naruto')
        client.get.return_value=[{'index':4,'realUrl':'https://mangapill.com/chapters/1-10004000/naruto-chapter-4'}]
        self.assertEqual(bridge.native_reader_url(client,data,source,8,4),'https://mangapill.com/chapters/1-10004000/naruto-chapter-4')
        client.get.return_value=[{'index':4,'realUrl':'https://other.example/chapter/4'}]
        with self.assertRaises(SourceError):bridge.native_reader_url(client,data,source,8,4)
        self.assertIsNone(bridge.native_reader_url(client,data,{**source,'baseUrl':'https://other.example'},8))
    def test_installed_trusted_extension_is_updated_instead_of_skipped(self):
        package='eu.kanade.tachiyomi.extension.all.mangaball'
        with patch.object(bridge,'extensions',return_value=[{'pkgName':package,'name':'Manga Ball','installed':True,'hasUpdate':True}]),patch.object(bridge,'Client') as client:
            bridge.install(package)
            client.return_value.get.assert_called_once_with('/extension/update/'+package,timeout=90)
            client.return_value.close.assert_called_once()

    def test_mangaball_language_filter_uses_exact_work_and_shared_cache(self):
        identity='685183da0b95030249822109';client=MagicMock();client.get.return_value={'realUrl':'https://mangaball.com/title-detail/'+identity}
        rows=[{'title_id':identity,'lang':'en'},{'title_id':identity,'lang':'jp'},{'title_id':'other','lang':'ru'}]
        with patch('source_parser.PublicHttp') as http:
            http.return_value.document.return_value=(json.dumps({'data':rows}),'','')
            self.assertEqual(bridge.mangaball_languages(client,8),{'en','ja'})
            self.assertEqual(bridge.mangaball_languages(client,8),{'en','ja'})
            http.return_value.document.assert_called_once();http.return_value.close.assert_called_once()
        client.get.return_value={'realUrl':'https://evil.example/title-detail/'+identity}
        with patch('source_parser.PublicHttp') as http:
            self.assertIsNone(bridge.mangaball_languages(client,9));http.assert_not_called()

    def test_public_chapter_form_accepts_only_the_fixed_read_only_json(self):
        from source_parser import PublicHttp
        url='https://mangaball.com/api/v1/chapter/chapter-listing-by-title-id'
        with patch('source_parser.requests.Session') as session:
            session.return_value.request.return_value.status_code=200
            http=PublicHttp(validate=lambda value:value)
            response,_=http._open(url,method='POST',data=b'{"title_id": "685183da0b95030249822109"}')
            self.assertEqual(session.return_value.request.call_args.kwargs['headers']['Content-Type'],'application/json')
            response.close()
            for target,body in [(url,b'{"password":"secret"}'),(url+'?other=1',b'{"title_id":"685183da0b95030249822109"}'),('https://other.example/api/v1/chapter/chapter-listing-by-title-id',b'{"title_id":"685183da0b95030249822109"}')]:
                with self.assertRaises(SourceError):http._open(target,method='POST',data=body)
            http.close()
    def test_failed_novelcool_extension_recovers_only_its_indexed_public_reader(self):
        with tempfile.TemporaryDirectory() as directory,patch.dict(os.environ,{'DATA_DIR':directory}):
            path=Path(directory)/'manga-discovery.sqlite'
            with closing(sqlite3.connect(path)) as db,db:
                db.execute('CREATE TABLE titles(id TEXT,metadata TEXT)')
                db.execute('INSERT INTO titles VALUES(?,?)',('suwayomi:2:1',json.dumps({'url':bridge.reference(1),'sourceUrl':'https://ru.novelcool.com/novel/Наруто.html'})))
            class Fake:
                def close(self):pass
                def get(self,*a,**kw):raise SourceError('HTTP 404')
            with patch.object(bridge,'Client',Fake),patch('manga_sources.inspect',return_value={'title':'Наруто','episodes':[]}) as native:
                self.assertEqual(bridge.inspect(bridge.reference(1))['title'],'Наруто')
                native.assert_called_once_with('https://ru.novelcool.com/novel/Наруто.html')
            self.assertIsNone(bridge.indexed_reader(bridge.reference(1,4)))
            with closing(sqlite3.connect(path)) as db,db:db.execute('UPDATE titles SET metadata=?',(json.dumps({'url':bridge.reference(1),'sourceUrl':'https://evil.example/novel/Наруто.html'}),))
            self.assertIsNone(bridge.indexed_reader(bridge.reference(1)))
    def test_mangadex_extension_failure_uses_same_uuid_and_language_native_adapter(self):
        uuid='6b1eb93e-473a-4ab3-9922-1a66d2a29a4a'
        class Fake:
            def close(self):pass
            def get(self,path,*a,**kw):
                if path=='/manga/1':return {'title':'Наруто','realUrl':'https://mangadex.org/title/'+uuid+'/naruto','source':{'id':'2','lang':'ru','name':'MangaDex'}}
                raise SourceError('HTTP 500')
        with patch.object(bridge,'Client',Fake),patch('manga_sources.inspect',return_value={'episodes':[],'available':False}) as native:
            self.assertFalse(bridge.inspect(bridge.reference(1))['available'])
            native.assert_called_once_with('https://mangadex.org/title/'+uuid+'?lang=ru')
        Fake.get=lambda *a,**kw: {'title':'Other','realUrl':'https://untrusted.example/title/'+uuid,'source':{'id':'2','lang':'ru','name':'MangaDex'}} if a[1]=='/manga/1' else (_ for _ in ()).throw(SourceError('HTTP 500'))
        with patch.object(bridge,'Client',Fake),patch('manga_sources.inspect') as native:
            with self.assertRaises(SourceError):bridge.inspect(bridge.reference(1))
            native.assert_not_called()

    def test_libgroup_title_and_saved_chapter_use_same_native_site_without_webview(self):
        class Fake:
            def close(self):pass
            def get(self,path,params=None,**kwargs):
                if path=='/manga/8':
                    self.assert_cached=params=={'onlineFetch':'false'}
                    return {'title':'Белый Кит','url':'/187444--mobidig','source':{'name':'HentaiLib','id':'4','lang':'ru','baseUrl':'https://hentailib.me'}}
                if path=='/manga/8/chapters':return [{'index':2,'url':'/187444--mobidig/chapter?volume=1&number=2&branch_id=10'}]
                raise AssertionError('Unexpected extension request '+path)
        with patch.object(bridge,'Client',Fake),patch('manga_sources.inspect',return_value={'pages':['https://images.example/p.jpg']}) as native:
            bridge.inspect(bridge.reference(8));self.assertEqual(native.call_args.args[0],'https://hentailib.me/ru/187444--mobidig')
            bridge.inspect(bridge.reference(8,2));self.assertEqual(native.call_args.args[0],'https://hentailib.me/ru/187444--mobidig/read/v1/c2?bid=10')

    def test_saved_dex_page_recovers_through_its_same_native_chapter(self):
        uuid='68112dc1-2b80-4f20-beb8-2f2a8716a430'
        class Fake:
            def close(self):pass
            def get(self,path,*args,**kwargs):
                if path=='/manga/8':return {'title':'Example','url':'/manga/'+uuid,'source':{'name':'MangaDex','id':'2','lang':'en','baseUrl':'https://mangadex.org'}}
                if path=='/manga/8/chapters':return [{'index':1,'url':'/chapter/'+uuid}]
                raise SourceError('HTTP 500')
        with patch.object(bridge,'Client',Fake),patch('manga_sources.inspect',return_value={'pages':['https://pages.example/1.jpg']}) as native,patch('source_parser.PublicHttp') as http:
            response=http.return_value._open.return_value=(MagicMock(), 'https://pages.example/1.jpg')
            response[0].iter_content.return_value=[b'\xff\xd8\xffimage-fixture']
            raw,mime=bridge.page_image(bridge.reference(8,1,0))
        self.assertEqual(mime,'image/jpeg');self.assertTrue(raw.startswith(b'\xff\xd8\xff'));self.assertEqual(native.call_args.args[0],'https://mangadex.org/chapter/'+uuid+'?lang=en');http.return_value.close.assert_called_once()

    def test_error_classification_is_bounded_and_never_returns_upstream_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            auth=Path(directory)/'auth';auth.write_text(json.dumps({'username':'fixture','password':'fixture-private'}))
            with patch.dict(os.environ,{'SUWAYOMI_AUTH_FILE':str(auth)}),patch('suwayomi_bridge.requests.Session') as session:
                response=session.return_value.get.return_value;response.status_code=500
                response.iter_content.return_value=iter([b'CEF is disabled private-provider-cookie=secret'])
                client=bridge.Client()
                with self.assertRaisesRegex(SourceError,'WebView') as failure:client.get('/source/list')
                self.assertNotIn('secret',str(failure.exception))
                response.close.assert_called_once();client.close()
    def test_every_suwayomi_request_is_counted_by_operation_source_and_outcome(self):
        with tempfile.TemporaryDirectory() as directory:
            auth=Path(directory)/'auth';auth.write_text(json.dumps({'username':'fixture','password':'fixture-private'}))
            with patch.dict(os.environ,{'SUWAYOMI_AUTH_FILE':str(auth),'DATA_DIR':directory,'SUWAYOMI_CALLS_TAG':'fixture'}),patch('suwayomi_bridge.requests.Session') as session:
                bridge._calls.clear();bridge._manga_sources.clear()
                response=session.return_value.get.return_value;response.status_code=200
                client=bridge.Client()
                response.iter_content.return_value=iter([b'{"mangaList":[{"id":42,"title":"A"}],"hasNextPage":false}'])
                client.get('/source/77/search',{'searchTerm':'A'})
                response.iter_content.return_value=iter([b'[{"index":1}]'])
                client.get('/manga/42/chapters')
                response.status_code=500;response.iter_content.return_value=iter([b'timed out'])
                with self.assertRaises(SourceError):client.get('/manga/42/chapter/1/page/0',image=True)
                with self.assertRaises(SourceError):client.get('/manga/9/chapter/1')
                client.close();bridge.flush_calls()
            lines=[json.loads(v) for v in (Path(directory)/bridge.CALLS_FILE).read_text().splitlines()]
        self.assertEqual(len(lines),1);self.assertEqual(lines[0]['process'],'fixture')
        self.assertEqual({k:v[0] for k,v in lines[0]['calls'].items()},
                         {'search|77|ok':1,'chapters|77|ok':1,'page|77|timeout':1,'chapter|-|upstream':1})
        self.assertEqual(bridge.call_kind('/source/list'),('source-list','-'))
        self.assertEqual(bridge.call_kind('/source/5/popular/3'),('catalogue','5'))
    def test_storage_errors_do_not_recommend_reopening_a_healthy_session(self):
        with tempfile.TemporaryDirectory() as directory:
            auth=Path(directory)/'auth';auth.write_text(json.dumps({'username':'fixture','password':'fixture-private'}))
            with patch.dict(os.environ,{'SUWAYOMI_AUTH_FILE':str(auth)}),patch('suwayomi_bridge.requests.Session') as session:
                client=bridge.Client();response=session.return_value.get.return_value;response.status_code=500
                for message in ['No space left on device','java.io.IOException: Disk quota exceeded']:
                    response.iter_content.return_value=iter([(message+' private-cookie=secret').encode()])
                    with self.assertRaisesRegex(SourceError,'заполнен кэш') as failure:client.get('/manga/1/chapter/2/page/0',image=True)
                    self.assertNotIn('secret',str(failure.exception));self.assertNotIn('HTTP 500',str(failure.exception))
                client.close()
    def test_identifiers_are_not_an_open_proxy(self):
        good='https://media.example/__manga/suwayomi/m/1/c/4/p/0'
        self.assertEqual(bridge.parse_reference(good),(1,4,0))
        for url in [good+'?url=http://127.0.0.1',good.replace('media.example','evil.example'),good.replace('https:','http:'),good.replace('/m/1','/m/0'),good.replace('/c/4','/c/0'),good.replace('/p/0','/p/-1'),good.replace('/p/0','/p/10000')]:self.assertIsNone(bridge.parse_reference(url))
        with patch.dict(os.environ,{'SUWAYOMI_URL':''}):self.assertIsNone(bridge.parse_reference(good))
    def test_chapter_number_is_not_the_source_index(self):
        class Fake:
            def close(self):pass
            def get(self,path,*a,**kw):
                if path=='/manga/1':return {'id':1,'title':'One Piece','source':{'id':'8448310129093543312','lang':'en','name':'MangaPill'}}
                if path.endswith('/chapters'):return [{'index':4,'chapterNumber':0,'name':'Volume 2 Chapter 0','scanlator':'Team'},{'index':5,'chapterNumber':12.5,'name':'Extra'}]
                if path.endswith('/chapter/4'):return {'pageCount':2}
                raise AssertionError(path)
        with patch.object(bridge,'Client',Fake):
            data=bridge.inspect(bridge.reference(1));self.assertEqual([x['number'] for x in data['episodes']],[12.5,0]);self.assertEqual(data['episodes'][1]['url'],bridge.reference(1,4));self.assertEqual(data['episodes'][1]['season'],2)
            data=bridge.inspect(bridge.reference(1,4));self.assertEqual(len(data['pages']),2);self.assertEqual(bridge.parse_reference(data['pages'][0]),(1,4,0))
            with self.assertRaises(SourceError):bridge.inspect(bridge.reference(1,999))
    def test_install_only_catalogued_packages(self):
        with patch.object(bridge,'extensions',return_value=[]),patch.object(bridge,'Client') as client:
            for name in ['../../etc/passwd','eu.kanade.tachiyomi.extension.en.unknown']:
                with self.assertRaises(SourceError):bridge.install(name)
            client.assert_not_called()
    def test_catalogued_mixed_case_package_installs_without_changing_its_id(self):
        package='eu.kanade.tachiyomi.extension.all.vinnieVeritas'
        row={'pkgName':package,'name':'Vinne Veritas - CCC','installed':False}
        with patch.object(bridge,'extensions',return_value=[row]),patch.object(bridge,'Client') as client:
            self.assertTrue(bridge.install(package)['installed'])
            client.return_value.get.assert_called_once_with('/extension/install/'+package,timeout=90)
            client.return_value.close.assert_called_once()
        with patch.object(bridge,'extensions',return_value=[]),patch.object(bridge,'Client') as client:
            with self.assertRaises(SourceError):bridge.install(package)
            client.assert_not_called()
    def test_source_search_requires_exact_title(self):
        class Fake:
            def close(self):pass
            def get(self,*a,**kw):return {'mangaList':[{'id':1,'title':'One Piece'},{'id':2,'title':'Unrelated Adventure'}]}
        with patch.object(bridge,'sources',return_value=[{'id':'8448310129093543312','lang':'en','name':'MangaPill'}]),patch.object(bridge,'Client',Fake):
            result=bridge.search({'kind':'manga','title':'One Piece','aliases':['ワンピース']},'en');self.assertEqual([x['title'] for x in result['results']],['One Piece']);self.assertIn('8448310129093543312',result['results'][0]['provider'])
    def test_every_installed_source_is_reachable_after_the_old_first_32(self):
        contacted=[]
        class Fake:
            def close(self):pass
            def get(self,path,*a,**kw):contacted.append(path);return {'mangaList':[{'id':int(path.split('/')[2]),'title':'One Piece'}]}
        sources=[{'id':str(9000000000000000000+i),'lang':'en','name':f'Source {i:03}'} for i in range(65)]
        offset=0;found=[]
        with patch.object(bridge,'sources',return_value=sources),patch.object(bridge,'Client',Fake):
            while True:
                result=bridge.search({'kind':'manga','title':'One Piece'},'en',offset=offset)
                self.assertLessEqual(result['window']['checked'],8);found.extend(result['results']);offset=result['window']['nextOffset']
                if not result['window']['hasMore']:break
        self.assertEqual(len(contacted),65);self.assertEqual(len({r['provider'] for r in found}),65);self.assertEqual(offset,65)
    def test_supported_catalog_keeps_multilingual_packages_and_excludes_other_languages(self):
        rows=[{'pkgName':lang,'name':lang,'lang':lang} for lang in ['ru','en','ja','ko','all','fr']]
        with patch.object(bridge,'extensions',return_value=rows):
            self.assertEqual({r['language'] for r in bridge.extension_catalog()['extensions']},{'ru','en','ja','ko','all'})
            self.assertEqual({r['language'] for r in bridge.extension_catalog('ja')['extensions']},{'ja','all'})
    def test_chapter_cbz_fetches_images_privately(self):
        from manga_download import download_chapter
        from PIL import Image
        buffer=io.BytesIO();Image.new('RGB',(16,16),'white').save(buffer,'PNG');raw=buffer.getvalue()
        class Http:
            def download(self,*a,**kw):raise AssertionError('Must not HTTP-fetch an identifier URL')
        with tempfile.TemporaryDirectory() as directory,patch.object(bridge,'inspect',return_value={'url':bridge.reference(1,4),'pages':[bridge.reference(1,4,0)]}),patch.object(bridge,'page_image',return_value=(raw,'image/png')):
            result=download_chapter(bridge.reference(1,4),directory,Http())
            with zipfile.ZipFile(result) as z:self.assertEqual(z.read('0001.png'),raw)

    def test_online_capability_uses_private_image_fetch(self):
        from fastapi import FastAPI
        from fastapi.testclient import TestClient
        import online_sessions as online
        online.sessions.clear();app=FastAPI();online.install(app,lambda:'owner')
        token,session=online.create('owner',{},'manga');key=session.resource(bridge.reference(1,4,0))
        with patch.object(bridge,'page_image',return_value=(b'image bytes','image/jpeg')) as image,patch('online_sessions.PublicHttp._open') as public:
            result=TestClient(app).get('/online/'+token+'/'+key)
        self.assertEqual(result.status_code,200);self.assertEqual(result.content,b'image bytes');self.assertEqual(result.headers['content-type'],'image/jpeg');public.assert_not_called();image.assert_called_once()
        self.assertEqual(TestClient(app).get('/online/'+token+'/unknown').status_code,410)
    def test_internal_client_never_follows_redirects_or_accepts_arbitrary_hosts(self):
        with patch.dict(os.environ,{'SUWAYOMI_URL':'http://evil.example:4567'}):
            with self.assertRaises(SourceError):bridge.Client()
        with tempfile.TemporaryDirectory() as directory:
            auth=Path(directory)/'auth';auth.write_text(json.dumps({'username':'test','password':'fixture-private'}))
            with patch.dict(os.environ,{'SUWAYOMI_AUTH_FILE':str(auth)}),patch('suwayomi_bridge.requests.Session') as session:
                client=bridge.Client();session.return_value.get.return_value.status_code=302
                with self.assertRaises(SourceError):client.get('/source/list')
                self.assertFalse(session.return_value.get.call_args.kwargs['allow_redirects']);self.assertFalse(session.return_value.trust_env)
                client.close()
