"""One metadata page per call; cursors use upstream pagination, never chapters."""
import json,re
from urllib.parse import urlsplit,urljoin,urlencode
from bs4 import BeautifulSoup
import httpx,requests
from content_source_routes import LIB,HTML
from content_sources import checked_get,permitted,html_terms,html_text,lib_terms,lib_titles,lib_metadata,ranobe_titles
from manga_source_tags import from_api,from_html,unique
from source_parser import SourceAccessError, SourceError, SourceTemporaryError

RANOBE_LIB={'type':'lib','kind':'ranobe','domain':'ranobelib.me','name':'Ранобэ · RanobeLib','site':3,'referer':'https://ranobelib.me/','eagerTerms':True}

def source_provider(spec):
    if spec.get('source',{}).get('id'):return 'suwayomi:'+str(spec['source']['id'])
    if spec.get('site') in {1,2,3,4}:return {1:'mangalib',2:'slashlib',3:'ranobelib',4:'hentailib'}[spec['site']]
    return {'hentaichan.cc':'hentaichan-cc','hentaichan.live':'hentaichan','h-chan.me':'hentaichan','manga-chan.me':'mangachan','hmanga.su':'hmanga','remanga.org':'remanga'}.get(spec['domain'],spec['domain'])

def base_sources(installed):
    from manga_source_coverage import SOURCES
    from manga_tag_policy import alias_domains
    from manga_native_sources import for_source
    from manga_profile_languages import included
    installed = [s for s in installed if included(s.get('lang'))]
    jobs=[];seen=set()
    for domain,name,integration,*_ in SOURCES:
        if integration=='closed':jobs.append({'type':'unsupported','domain':domain,'name':name,'reason':'Сайт закрыт'});continue
        if domain in LIB:
            site,referer=LIB[domain];jobs.append({'type':'lib','domain':domain,'name':name,'site':site,'referer':referer});continue
        if domain=='remanga.org':
            # The HTML front is CAPTCHA-gated; the public JSON catalogue is not.
            jobs.append({'type':'remanga','domain':domain,'name':name});continue
        hosts=set(alias_domains(domain));matches=[s for s in installed if urlsplit(s.get('baseUrl','')).hostname in hosts]
        if not matches:
            matches=[s for s in installed if s.get('name','').casefold()==name.casefold() or (name=='AllHentai' and s.get('name')=='AllHentai')]
        # These extensions discard collapsed catalogue tags, and some return an
        # empty popular list even while the public catalogue is available.
        if domain in {'hentaichan.live','manga-chan.me'}:
            url,allowed=HTML[domain]
            # HentaiChan cards belong to the native reader's source, not to
            # the retiring Suwayomi HenChan extension.
            jobs.append({'type':'html','domain':domain,'name':name,'url':url,'hosts':sorted(allowed),
                         **({'source':matches[0]} if matches and domain!='hentaichan.live' else {})})
        elif domain=='h-chan.me':
            jobs.append({'type':'mirror','domain':domain,'name':name,'primary':'hentaichan.live'})
        elif domain=='henchan.pro':
            # This requested address currently serves a parked domain, not the
            # HenChan extension's different .live catalogue. Audit it separately.
            url,allowed=HTML[domain];jobs.append({'type':'html','domain':domain,'name':name,'url':url,'hosts':sorted(allowed)})
        elif matches:
            for source in matches:
                sid=str(source['id'])
                if sid in seen:continue
                seen.add(sid);jobs.append({'type':'bridge','domain':domain,'name':name+' · '+source.get('lang',''),
                    'source':{key:source.get(key) for key in ('id','name','lang','baseUrl','isNsfw')}})
        elif domain in HTML:
            url,allowed=HTML[domain];jobs.append({'type':'html','domain':domain,'name':name,'url':url,'hosts':sorted(allowed)})
        else:jobs.append({'type':'unsupported','domain':domain,'name':name,'reason':'Нет доступного каталога или установленного адаптера'})
    for source in installed:
        if str(source['id']) not in seen and (adapter:=for_source(source)):
            jobs.append({'type':'bridge','domain':urlsplit(adapter.ROOT).hostname,
                         'name':adapter.NAME+' · '+source['lang'],
                         'source':{key:source.get(key) for key in ('id','name','lang','baseUrl','isNsfw')}})
    # RanobeLib is the LibGroup catalogue of site 3: the same 'lib' listing
    # job, host pace and slots as MangaLib, written as ranobe content rows.
    jobs.append(dict(RANOBE_LIB))
    for kind in ('anime','manga','ranobe'):jobs.append({'type':'anilist','kind':kind,'domain':'anilist.co','name':{'anime':'Аниме','manga':'Манга','ranobe':'Ранобэ'}[kind]+' · AniList'})
    for kind,name in (('anime','Аниме'),('ranobe','Ранобэ')):
        jobs.append({'type':'anilist-trending','kind':kind,'domain':'anilist.co','name':name+' · Популярное сейчас'})
    for kind in ('movie','tv'):jobs.append({'type':'kinobox','kind':kind,'domain':'fbphdplay.top','name':('Фильмы' if kind=='movie' else 'Сериалы')+' · Kinobox'})
    for kind,name in (('movie','Фильмы'),('tv','Сериалы')):
        jobs.append({'type':'omdb','kind':kind,'domain':'www.omdb.org','name':name+' · omdb'})
    # Doramas: TVmaze's open show index, scripted series of six countries.
    jobs.append({'type':'doramas','kind':'tv','domain':'api.tvmaze.com','name':'Дорамы · TVmaze'})
    jobs.append({'type':'books','kind':'book','domain':'openlibrary.org','name':'Книги · Open Library'})
    # Gutenberg's whole catalogue is one CSV feed: one request per weekly run.
    jobs.append({'type':'gutenberg','kind':'book','domain':'www.gutenberg.org','name':'Книги · Project Gutenberg'})
    # The whole HanimeTV catalogue is one cached feed: one request per crawl.
    jobs.append({'type':'hanime','kind':'anime','domain':'hanime.tv','name':'Хентай · HanimeTV'})
    # hanime1.me pages its whole listing; page 1 also queues its genre routes.
    jobs.append({'type':'hanime1','kind':'anime','domain':'hanime1.me','name':'Хентай · Hanime1'})
    # HentaiMama: its series archive, then each series page (genres, studio, episodes).
    jobs.append({'type':'hentaimama','kind':'anime','domain':'hentaimama.io','name':'Хентай · HentaiMama'})
    # WatchHentai: its series archive (genre menu on page 1), then each series page.
    jobs.append({'type':'watchhentai','kind':'anime','domain':'watchhentai.net','name':'Хентай · WatchHentai'})
    # OHentai: its one-page series list, its tag dictionary, then each series page.
    jobs.append({'type':'ohentai','kind':'anime','domain':'ohentai.org','name':'Хентай · OHentai'})
    # HentaiHaven: its WordPress REST list of series (years, genres, then 100 series a request).
    jobs.append({'type':'hentaihaven','kind':'anime','domain':'hentaihaven.xxx','name':'Хентай · HentaiHaven'})
    # Its Rule 34 section: term dictionaries, then 100 clips a request; the
    # same host, so it shares the series job's pace and slot.
    jobs.append({'type':'hentaihaven-rule34','kind':'anime','domain':'hentaihaven.xxx','name':'Хентай · HentaiHaven · Rule 34'})
    return jobs

# A distinct address that serves the same catalogue as another source:
# y.hentaichan.live is HentaiChan's news front page, every card links x17.h-chan.me.
HTML_MIRRORS={'y.hentaichan.live':'Зеркало hentaichan.live: та же база x17.h-chan.me'}

def parked(soup):
    """A domain-parking page ("This domain may be for sale"), not a catalogue."""
    meta=soup.select_one('meta[name="description"]')
    text=(meta.get('content','') if meta else '')+' '+' '.join(s.get('src','') for s in soup.select('script[src]'))
    return bool(re.search(r'domain may be for sale|abovedomains\.com|sedoparking\.com|parkingcrew\.net',text,re.I))

def headers(spec):
    result={'Site-id':str(spec['site']),'Referer':spec['referer'],'Accept':'application/json','User-Agent':'MediaVault-Catalogue/1.0'}
    if spec.get('kind')=='ranobe':result['Origin']=spec['referer'].rstrip('/')
    if spec['type']=='lib-detail':
        from catalogue_lib_auth import token
        if value:=token(spec['site']):result['Authorization']='Bearer '+value
    return result

def next_html(raw,url,hosts,page):
    soup=BeautifulSoup(raw,'html.parser')
    for node in soup.select('a[rel~="next"],link[rel~="next"],.pagination a.next,.nav-links a.next,a.nextpostslink'):
        target=urljoin(url,node.get('href',''))
        if urlsplit(target).scheme=='https' and urlsplit(target).hostname in hosts and target!=url:return {'url':target,'page':page+1}
    from urllib.parse import parse_qs
    candidates=[]
    for node in soup.select('.pagination a[href],.navigation a[href],.nav-links a[href]'):
        target=urljoin(url,node['href']);p=urlsplit(target);query=parse_qs(p.query)
        number=next(iter(query.get('page',[]) or query.get('paged',[])),None)
        if number is None:
            match=re.search(r'/page/(\d+)',p.path);number=match[1] if match else None
        if number and str(number).isdigit() and int(number)>page and p.scheme=='https' and p.hostname in hosts:candidates.append((int(number),target))
    if candidates:
        number,target=min(candidates);return {'url':target,'page':number}
    return None

def html_rows(raw,url):
    from content_sources import html_titles
    rows=html_titles(raw,url,'','tag')
    if rows:return rows
    # Next.js catalogues can expose plain title links without the older wrappers.
    from manga_sources import CARD_READERS,site_for
    site=site_for(url)
    if not site or site.family in CARD_READERS:return []
    result={};soup=BeautifulSoup(raw,'html.parser')
    for anchor in soup.select('a[href*="/manga/"]'):
        target=urljoin(url,anchor.get('href',''));p=urlsplit(target);title=anchor.get_text(' ',strip=True)
        if not title or len(title)>500 or site_for(target)!=site or not re.fullmatch(r'/manga/[\w-]+/?',p.path):continue
        result[target]={'kind':'manga','title':title,'aliases':[title],'provider':site.id,'providerName':site.name,'url':target,'sourceUrl':target,'language':'ru','tags':[],'genres':[]}
    return list(result.values())

def fetch(spec,cursor):
    page=int(cursor.get('page',1));kind=spec['type'];details=[];vocabulary=[]
    if kind=='unsupported':return {'rows':[],'next':None,'state':'unsupported','reason':spec['reason']}
    if kind=='mirror':return {'rows':[],'next':None,'state':'done','reason':'Зеркало '+spec['primary']}
    if kind=='omdb':
        from catalogue_omdb import catalogue
        return catalogue(spec['kind'],cursor)
    if kind=='doramas':
        from catalogue_doramas import catalogue
        return catalogue(cursor)
    if kind=='hanime':
        from catalogue_hanime import catalogue
        return catalogue(cursor)
    if kind=='hanime1':
        from catalogue_hanime1 import catalogue
        return catalogue(spec,cursor)
    if kind=='hentaimama':
        from catalogue_hentaimama import catalogue
        return catalogue(spec,cursor)
    if kind=='watchhentai':
        from catalogue_watchhentai import catalogue
        return catalogue(spec,cursor)
    if kind=='ohentai':
        from catalogue_ohentai import catalogue
        return catalogue(spec,cursor)
    if kind=='hentaihaven':
        from catalogue_hentaihaven import catalogue
        return catalogue(spec,cursor)
    if kind=='hentaihaven-rule34':
        from catalogue_hentaihaven_rule34 import catalogue
        return catalogue(spec,cursor)
    if kind=='gutenberg':
        from catalogue_gutenberg import catalogue
        return catalogue(spec,cursor)
    if kind in {'lib','lib-detail','lib-vocabulary'}:
        with httpx.Client(http2=True,timeout=15,headers=headers(spec)) as client:
            root='https://api.cdnrulib.link';hosts={'api.cdnrulib.link'}
            if kind=='lib-vocabulary':
                raw,_=checked_get(client,root+'/api/constants?fields[]=genres&fields[]=tags',hosts)
                return {'rows':[],'next':None,'vocabulary':lib_terms(raw,spec['site'])}
            if kind=='lib-detail':
                raw,_=checked_get(client,root+'/api/manga/'+spec['slug']+'?fields[]=genres&fields[]=tags&fields[]=summary&fields[]=otherNames',hosts)
                data=json.loads(raw).get('data') or {}
                if not data.get('id') and not data.get('slug_url'):raise SourceError('Источник не предоставил метаданные карточки')
                metadata=lib_metadata(data);row={**spec['row'],**metadata,**from_api(data),'metadataInspected':True}
                if metadata.get('aliases'):row['title']=metadata['aliases'][0]
                if not row.get('title','').strip():raise SourceError('Источник пока не опубликовал название этой записи')
                return {'rows':[row],'next':None}
            params=[('site_id[]',spec['site']),('page',page)]
            if cursor.get('seed'):params.append(('seed',cursor['seed']))
            if spec.get('term'):params.append(('genres[]' if spec['term']['category']=='genre' else 'tags[]',spec['term']['sourceId']))
            raw,_=checked_get(client,root+'/api/manga?'+urlencode(params),hosts);data=json.loads(raw)
            if not isinstance(data.get('data'),list):raise SourceError('Источник изменил структуру каталога')
            term=spec.get('term') or {};ranobe=spec.get('kind')=='ranobe'
            rows=(ranobe_titles if ranobe else lib_titles)(data,spec['site'],term.get('label',''),term.get('category','tag'))
            # Ranobe rows go to content_titles; the lazy card details below
            # are manga catalog_titles records.
            for row in [] if ranobe else rows:
                slug=urlsplit(row['url']).path.rstrip('/').split('/')[-1]
                details.append({**spec,'type':'lib-detail','slug':slug,'row':row})
            meta=data.get('meta') or {};more=meta.get('has_next_page')
            if more is None:more=bool(data.get('links',{}).get('next')) if 'links' in data else bool(rows)
            # An incomplete listing stub must remain queued for its own detail
            # fetch, without stopping every subsequent catalogue page.
            return {'rows':[r for r in rows if r.get('title','').strip()],'next':{'page':page+1,'seed':meta.get('seed') or cursor.get('seed')} if more else None,'details':details}
    if kind in {'remanga','remanga-vocabulary'}:
        from source_parser import PublicHttp
        import manga_remanga
        http=PublicHttp(timeout=(3,15))
        try:
            if kind=='remanga-vocabulary':return {'rows':[],'next':None,'vocabulary':manga_remanga.vocabulary(http)}
            term=spec.get('term') or {};identity=term.get('sourceId')
            result=manga_remanga.catalogue_page(page,http,genre=identity if term.get('category')=='genre' else None,category=identity if term and term.get('category')!='genre' else None)
            return result
        finally:http.close()
    if kind in {'bridge','bridge-detail','bridge-vocabulary'}:
        from manga_native_sources import catalogue_job,for_source
        from suwayomi_bridge import Client,configured,filter_vocabulary,filtered_page
        adapter = for_source(spec['source'])
        fallback = cursor.get('route') == 'suwayomi' or spec.get('route') == 'suwayomi'
        if adapter and not fallback:
            try:
                return catalogue_job(adapter,spec,page,cursor)
            except (SourceAccessError, SourceTemporaryError):
                # A different pager can start a new scan. Preserve any ongoing cursor.
                if kind != 'bridge' or page != 1 or spec.get('term') or not configured():
                    raise
                fallback = True
        from manga_discovery import result_row
        from manga_solver import source_timeout
        client=Client()
        try:
            if kind=='bridge-vocabulary':return {'rows':[],'next':None,'vocabulary':filter_vocabulary(client,spec['source']['id'])}
            if kind=='bridge-detail':
                data=client.get('/manga/'+str(spec['manga']),{'onlineFetch':'true'},timeout=source_timeout(spec['source']['id'],25))
                if not data.get('title'):raise SourceError('Адаптер не предоставил метаданные карточки')
                found=from_api(data);row=spec['row']
                # Keep a label learned from the extension's own filter listing.
                for field in ('tags','genres'):found[field]=unique([*(found.get(field) or []),*(row.get(field) or [])])
                updated=__import__('manga_discovery').result_row(spec['source'],data)
                return {'rows':[{**row,**(updated or {}),'description':str(data.get('description') or '')[:12000],**found,'metadataInspected':True}],'next':None}
            source=spec['source'];term=spec.get('term')
            data=filtered_page(client,source['id'],term,page) if term else client.get('/source/'+str(source['id'])+'/popular/'+str(page),timeout=source_timeout(source['id'],25))
            if not isinstance(data.get('mangaList'),list) or not isinstance(data.get('hasNextPage'),bool):raise SourceError('Адаптер не предоставил пагинацию каталога')
            if page==1 and not data['mangaList'] and not spec.get('term'):raise SourceError('Адаптер вернул пустую первую страницу каталога')
            rows=[];field='genres' if term and term.get('category')=='genre' else 'tags'
            for raw in data['mangaList']:
                row=result_row(source,raw)
                if not row:continue
                # A title listed under the extension's own filter carries that label.
                if term:row[field]=unique([*(row.get(field) or []),term['label']])
                detail={**{k:v for k,v in spec.items() if k!='term'},'type':'bridge-detail','manga':raw['id'],'row':row}
                if fallback:detail['route']='suwayomi'
                rows.append(row);details.append(detail)
            next_cursor={'page':page+1} if data['hasNextPage'] else None
            if fallback and next_cursor:next_cursor['route']='suwayomi'
            return {'rows':rows,'next':next_cursor,'details':details}
        finally:client.close()
    if kind=='html' and not spec.get('term'):
        if spec['domain'] in HTML_MIRRORS:
            return {'rows':[],'next':None,'state':'done','noListing':True,'reason':HTML_MIRRORS[spec['domain']]}
        if spec['domain']=='hentaichan.live' and (spec.get('source') or {}).get('id'):
            # The same site under the old HenChan bridge id: one walk is enough.
            return {'rows':[],'next':None,'state':'done','noListing':True,'reason':'Каталог hentaichan.live читает основное задание источника'}
    if kind in {'html','html-detail'}:
        url=cursor.get('url') or spec['url'];hosts=set(spec['hosts'])
        if kind=='html' and spec['domain']=='hentaichan.live':
            from catalogue_html import listing_url
            url=listing_url(url,page)
        with requests.Session() as session:
            from content_sources import UA
            session.headers.update({'User-Agent':UA,'Referer':'https://'+urlsplit(url).hostname+'/','Accept':'text/html'})
            if not permitted(session,url,hosts):raise SourceError('Источник не разрешил получение каталога')
            raw,final=checked_get(session,url,hosts,timeout=30)
        raw=html_text(raw)
        soup=BeautifulSoup(raw,'html.parser')
        from manga_sources import guard
        guard(soup)
        if kind=='html' and parked(soup):
            return {'rows':[],'next':None,'state':'done','noListing':True,'reason':'Домен припаркован и выставлен на продажу: каталога на сайте нет'}
        if kind=='html-detail':
            if urlsplit(final).path.rstrip('/')!=urlsplit(url).path.rstrip('/'):
                raise SourceError('Источник перенаправил карточку на другое произведение')
            if spec['domain']=='hentaichan.cc':
                from manga_hentaichan_cc import catalogue_metadata
                metadata=catalogue_metadata(soup)
                if metadata['sourceMetadataVersion']<2:raise SourceError('Не получен полный список тегов карточки HentaiChan.cc')
                return {'rows':[{**spec['row'],**metadata,'metadataInspected':True}],'next':None}
            from catalogue_html import SPECIAL,metadata as source_metadata
            metadata=source_metadata(soup,spec['domain']) if spec['domain'] in SPECIAL else {}
            description=soup.select_one('meta[property="og:description"],meta[name="description"]')
            summary=soup.select_one('.description-summary,.summary__content,[itemprop="description"],.manga-description')
            text=summary.get_text(' ',strip=True) if summary else description.get('content','') if description else ''
            if text:metadata['description']=str(text)[:12000]
            cover=soup.select_one('meta[property="og:image"]')
            if cover:
                from content_catalog import safe_url
                value=safe_url(urljoin(final,cover.get('content','')))
                if value:metadata['cover']=value
            for node in soup.select('nav,aside,footer,.sidebar,.tagcloud,.tag-cloud,.related,.recommendations'):node.decompose()
            generic=from_html(soup)
            for field in ('tags','genres'):generic[field]=unique([*generic[field],*(metadata.get(field) or [])])
            return {'rows':[{**spec['row'],**metadata,**generic,'metadataInspected':True}],'next':None}
        if spec['domain']=='hentaichan.cc':
            from manga_hentaichan_cc import catalogue_page
            result=catalogue_page(raw,final,page)
            for row in result['rows']:
                if spec.get('term'):row['tags']=unique([*row.get('tags',[]),spec['term']['label']])
                details.append({**spec,'type':'html-detail','url':row['url'],'row':row})
            return {**result,'details':details}
        from catalogue_html import SPECIAL,catalogue
        if spec['domain'] in SPECIAL:
            result=catalogue(raw,final,spec,page)
            for row in result['rows']:
                if spec.get('term'):
                    field='genres' if spec['term'].get('category')=='genre' else 'tags'
                    row[field]=unique([*row.get(field,[]),spec['term']['label']])
                details.append({**spec,'type':'html-detail','url':row['url'],'row':row})
            return {**result,'details':details,'vocabulary':result.get('vocabulary',html_terms(raw,final,hosts))}
        rows=html_rows(raw,final)
        if not rows:raise SourceError('Не удалось прочитать карточки каталога')
        if spec.get('term'):
            term=spec['term'];field='genres' if term.get('category')=='genre' else 'tags'
            for row in rows:row[field]=list(dict.fromkeys([*(row.get(field) or []),term['label']]))
        for row in rows:details.append({**spec,'type':'html-detail','url':row['url'],'row':row})
        return {'rows':rows,'next':next_html(raw,final,hosts,page),'details':details,'vocabulary':html_terms(raw,final,hosts)}
    from metadata_catalog import get_json
    from content_metadata import anilist_rows,movie_rows
    if kind in {'anilist','anilist-trending'}:
        from metadata_catalog import MEDIA_FIELDS
        media='ANIME' if spec['kind']=='anime' else 'MANGA'
        formats=',format_in:[NOVEL]' if spec['kind']=='ranobe' else ',format_not_in:[NOVEL]' if spec['kind']=='manga' else ''
        if kind=='anilist-trending':
            query='{Page(perPage:40){media(type:'+media+',sort:[TRENDING_DESC,POPULARITY_DESC,SCORE_DESC,ID],status_in:[FINISHED,RELEASING,HIATUS]'+formats+'){'+MEDIA_FIELDS+'}}}'
            rows=anilist_rows(anilist_json({'query':query}),spec['kind'])
            if not rows:raise SourceError('Каталог не предоставил популярные релизы')
            return {'rows':rows,'next':None,'total':len(rows)}
        term=spec.get('term')
        if not term:return anilist_span(spec,cursor,media,formats,MEDIA_FIELDS)
        # A genre/tag listing ends at AniList's 5000-entry depth; the id-span
        # walk above already covers every title past it.
        if (page-1)*40>=5000:return {'rows':[],'next':None,'total':None}
        definition=',$term:[String]' if term else '';argument=','+('genre_in' if term.get('field')=='genre' else 'tag_in')+':$term' if term else ''
        body={'query':'query($page:Int'+definition+'){Page(page:$page,perPage:40){pageInfo{hasNextPage,total}media(type:'+media+',sort:ID'+formats+argument+'){'+MEDIA_FIELDS+'}}}','variables':{'page':page,**({'term':[term['label']]} if term else {})}}
        data=anilist_json(body);info=data.get('data',{}).get('Page',{}).get('pageInfo') or {}
        if 'hasNextPage' not in info:raise SourceError('Каталог не предоставил пагинацию')
        return {'rows':anilist_rows(data,spec['kind']),'next':{'page':page+1} if info['hasNextPage'] else None,'total':info.get('total')}
    if kind=='kinobox':
        data=get_json('https://fbphdplay.top/api/popular',params={'page':page,'type':'series' if spec['kind']=='tv' else 'films'});rows=movie_rows(data,spec['kind'])
        return {'rows':rows,'next':{'page':page+1} if rows else None}
    if kind=='books':
        params={'limit':40,'offset':(page-1)*40,'sort':'key','fields':'key,title,subject,first_publish_year,cover_i'}
        params.update({'subject':spec['term']['label']} if spec.get('term') else {'q':'*:*'})
        data=get_json('https://openlibrary.org/search.json',params=params);rows=[]
        for item in data.get('docs',[]):
            identity=str(item.get('key','')).removeprefix('/works/')
            if not re.fullmatch(r'OL\d+W',identity) or not item.get('title'):continue
            rows.append({'id':'openlibrary:'+identity,'provider':'openlibrary','providerId':identity,'kind':'book','title':item['title'],'ids':{'openlibrary':identity},'genres':item.get('subject') or [],'tags':[],'year':item.get('first_publish_year'),'sourceUrl':'https://openlibrary.org/works/'+identity,'cover':'https://covers.openlibrary.org/b/id/'+str(item['cover_i'])+'-L.jpg' if item.get('cover_i') else ''})
        total=int(data.get('numFound') or 0)
        return {'rows':rows,'next':{'page':page+1} if rows and page*40<total else None,'total':total}
    raise SourceError('Неизвестный адаптер каталога')

# AniList never serves past the 5000th entry of one listing ("Page depth
# exceeds maximum"), so the full AniList crawl walks the id space instead:
# each cursor is a span of ids, paged inside the span, and the newest id seen
# by the same request tells where the space ends. Every title gets the same
# rows and the same ingest as before; only the walk changes.
ANILIST_SPAN=2000
class AniListBusy(SourceError):
    """AniList answered 429: the crawler slows this host down instead of resting it."""
    class response:status_code=429
def anilist_json(body):
    from metadata_catalog import get_json
    try:return get_json('https://graphql.anilist.co',body=body)
    except SourceError as error:
        if 'частоту' in str(error):raise AniListBusy(str(error)) from error
        raise
def anilist_span(spec,cursor,media,formats,fields,request=None):
    from content_metadata import anilist_rows
    request=request or anilist_json
    start=max(0,int(cursor.get('from',0)));page=max(1,int(cursor.get('span',1))) if 'from' in cursor else 1
    query=('query($ids:[Int],$page:Int){a:Page(page:$page,perPage:40){pageInfo{hasNextPage}media(type:'+media+',id_in:$ids,sort:ID'+formats+'){'+fields+'}}'
           'b:Page(perPage:1){media(type:'+media+',sort:ID_DESC'+formats+'){id}}}')
    data=request({'query':query,'variables':{'ids':list(range(start+1,start+ANILIST_SPAN+1)),'page':page}}).get('data') or {}
    info=(data.get('a') or {}).get('pageInfo') or {};newest=((data.get('b') or {}).get('media') or [{}])[0].get('id')
    if 'hasNextPage' not in info or not isinstance(newest,int):raise SourceError('Каталог не предоставил пагинацию')
    rows=anilist_rows({'data':{'Page':data['a']}},spec['kind'])
    after=None if start+ANILIST_SPAN>=newest else {'from':start+ANILIST_SPAN,'span':1}
    following={'from':start,'span':page+1} if info['hasNextPage'] else after
    # One request per turn, so the indexer's per-host pace covers every call;
    # a span without titles of this kind (ids of the other media type) is an
    # expected empty page, not a broken source.
    return {'rows':rows,'next':following,'total':None,'emptySpan':not rows}
