"""Enumerate public translation choices without resolving expiring video links.

AnimeGO provider/episode attributes follow the MIT AnimeParsers reference.
CVH uses only its two public, explicitly allowlisted playback endpoints.
"""
import hashlib
import re
import unicodedata
import time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit, urljoin
from bs4 import BeautifulSoup
from source_parser import SourceError, public_url, public_player_html, is_alloha_player

KODIK={'kodikplayer.com','kodik.info','kodik.biz','kodik.cc','aniqit.com'}
CVH_API='https://plapi.cdnvideohub.com/api/v1/player/sv'


def player_name(url):
    host=urlsplit(url).hostname or ''
    from anistar_source import is_player
    if is_player(url):return 'AniStar'
    if host in {'jut.su','www.jut.su'}:return 'Jut.su'
    if is_alloha_player(url):return 'Alloha (динамический)'
    if host in KODIK:return 'Kodik'
    if 'aniboom' in host:return 'Aniboom'
    if 'sibnet' in host:return 'Sibnet'
    if 'cdnvideohub' in host or '/cdn-iframe/' in url:return 'CVH'
    if host in {'vk.com','vkvideo.ru','vk.ru','m.vk.com','m.vk.ru'}:return 'VK Video'
    if host in {'aser.pro','amd.online','animedia.online'}:return 'Animedia'
    if 'anilibr' in host or 'aniliberty' in host:return 'AniLiberty'
    return host


# Ukrainian dubs: Ukrainian-only letters, explicit markers, or studios that only
# publish in Ukrainian. Russian labels never contain і/ї/є/ґ.
UKRAINIAN_VOICE=re.compile(r"[іїєґ]|укр|україн|ukrain|\bukr\b|\bua\b|\(ua\)|uateam|fanvoxua|так\s*треба|tak\s*treba|amanogawa|unimay|inari\s*dub|dniprofilm|le\s*doyen|postmodern|\bqtv\b|\bictv\b|1\+1|\b[іi]нтер\b|новий\s*канал|cinemaker|gwean|струґачка|струга?чка",re.I)
RUSSIAN_VOICE=re.compile(r"\b(?:рус(?:ский|ская|ские|ская озвучка)?|russian|rus|ru|ani\s*dub|ani\s*libria(?:\.tv)?|ani\s*liberty(?:\.tv)?|анилибрия|animevost|animedia|studio\s*band|студийн(?:ая|ой)\s*баз[аы]|lost\s*film(?:\.tv)?|new\s*studio|кубик\s+в\s+кубе)\b",re.I)
ORIGINAL_LANGUAGES=(
    ('en', re.compile(r'\b(?:английск\w*|english|eng)\b',re.I)),
    ('ja', re.compile(r'\b(?:японск\w*|japanese)\b|日本語',re.I)),
    ('ko', re.compile(r'\b(?:корейск\w*|korean)\b|한국어',re.I)),
)


def voice_language(name, current='und'):
    label = str(name or '')
    if current in {'und','ru'} and UKRAINIAN_VOICE.search(label):return 'uk'
    if current in {'und','ru'}:
        for language, pattern in ORIGINAL_LANGUAGES:
            if pattern.search(label):return language
    if current=='und' and RUSSIAN_VOICE.search(label):return 'ru'
    return current or 'und'


def alloha_voice_language(name):
    if re.search(r'оригинал|original', name, re.I):
        return voice_language(name)
    return voice_language(name, 'ru')


def translation_kind(name, explicit=''):
    text=str(explicit or name).casefold()
    if re.search(r'subtitle|субтит|\bsubs?\b',text):return 'subtitles'
    if re.search(r'\b(?:original|оригинал\w*)\b',text):return 'original'
    return 'voice'


def normalized_studio(value):
    key=re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',value).casefold())
    return 'anilibria' if key in {'anilibria','anilibriatv','aniliberty','anilibertytv'} else key


def choice(name, url, *, identity='', kind='', language='und', player='', episodes=None):
    url=public_url(url,resolve_dns=False)
    label=' '.join(str(name or '').split())[:120]
    return {'id':str(identity) or hashlib.sha256(url.encode()).hexdigest()[:20],
            'name':label or 'Название перевода не указано','url':url,'player':player or player_name(url),
            'kind':translation_kind(label,kind),'language':language,'named':bool(label),
            'episodes':episodes or []}

def alloha_choices(text,base,*,season=None):
    """Read the published episode table and its actual translation IDs."""
    import json
    if not is_alloha_player(base):return [],[]
    match=re.search(r"const\s+fileList\s*=\s*JSON\.parse\('((?:[^'\\]|\\.)*)'\)",text,re.S)
    if not match:return [],[]
    try:data=json.loads(match[1].replace("\\'","'").replace('\\\\','\\'))
    except (ValueError,TypeError):return [],[]
    groups={};seasons=[];parts=urlsplit(base);params=dict(parse_qsl(parts.query));selected=str(season) if season is not None else params.get('season')
    if data.get('type')=='movie':
        # Films publish a different table (cut / translation / release quality).
        # Keep the currently published cut; switching cut IDs would change the
        # selected film version. Numeric translation= is the public selector.
        cut=(data.get('active') or {}).get('typeList')
        variants=(data.get('all') or {}).get(cut,{})
        for releases in variants.values() if isinstance(variants,dict) else []:
            if not isinstance(releases,dict):continue
            for row in releases.values():
                if not isinstance(row,dict) or not isinstance(row.get('id_translation'),int) or not row.get('translation'):continue
                identity=str(row['id_translation']);label=str(row['translation'])[:120]
                target=urlunsplit(parts._replace(query=urlencode({**params,'translation':identity}),fragment=''))
                language=alloha_voice_language(label)
                groups.setdefault(identity,choice(label,target,identity='alloha:'+identity,player='Alloha',language=language,
                    episodes=[{'number':1,'season':1,'url':target,'title':'Фильм'}]))
        return list(groups.values()),[]
    def url(season,episode,translation):
        return urlunsplit(parts._replace(query=urlencode({**params,'season':season,'episode':episode,'translation':translation}),fragment=''))
    for season, episodes in (data.get('all') or {}).items():
        if not str(season).isdigit() or not isinstance(episodes, (dict, list)):
            continue
        seasons.append({'number': int(season), 'name': 'Сезон ' + str(season), 'url': None})
        if selected and selected != str(season):
            continue
        entries = episodes.items() if isinstance(episodes, dict) else enumerate(episodes)
        for number, variants in entries:
            if not str(number).isdigit() or not isinstance(variants, (dict, list)):
                continue
            rows = variants.values() if isinstance(variants, dict) else variants
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get('id_translation'), int) or not row.get('translation'):
                    continue
                identity = str(row['id_translation'])
                entry = {'number': int(number), 'season': int(season), 'url': url(season, number, identity),
                         'title': 'Спецвыпуск' if int(number) == 0 else 'Серия ' + str(number)}
                group = groups.setdefault(identity, {'name': str(row['translation'])[:120], 'entries': {}})
                group['entries'].setdefault((int(season), int(number)), entry)
    choices = []
    for identity, value in groups.items():
        entries = sorted(value['entries'].values(), key=lambda entry: (entry['season'], entry['number']))
        first = next((entry for entry in entries if entry['number'] > 0), entries[0])
        choices.append(choice(value['name'], first['url'], identity='alloha:' + identity, player='Alloha',
                              language=alloha_voice_language(value['name']), episodes=entries))
    return choices, sorted(seasons, key=lambda item: item['number'])


def animego_buttons(text,base):
    result=[]
    for button in BeautifulSoup(public_player_html(text,base),'html.parser').select('[data-player][data-translation-title]'):
        raw=button.get('data-player')
        if not raw:continue
        try:
            result.append(choice(button.get('data-translation-title'),urljoin(base,raw),
                identity=button.get('data-ptranslation',''),player=button.get('data-provider-title') or '',
                kind=button.get('data-translation-type','')))
        except SourceError:continue
    return result


def animego_episode_pages(text,base):
    result=[]
    for node in BeautifulSoup(public_player_html(text,base),'html.parser').select('[data-episode][data-episode-number]'):
        identity,number=node.get('data-episode',''),node.get('data-episode-number','')
        if identity.isdigit() and number.isdigit() and 0<int(number)<=10000:
            result.append({'number':int(number),'url':urljoin(base,'/player/videos/'+identity),'title':'Серия '+number})
    return list({(e['number'],e['url']):e for e in result}.values())


def relay_url(url, selected):
    root=urlsplit(url)
    params=dict(parse_qsl(root.query))
    params.update(mv_translation=selected['id'],mv_player=selected['player'])
    return urlunsplit((root.scheme,root.netloc,root.path,urlencode(params),''))


def relay_selection(url):
    parts=urlsplit(url);params=dict(parse_qsl(parts.query))
    identity=params.pop('mv_translation',None);player=params.pop('mv_player',None)
    if identity is None:return None
    if parts.hostname not in {'animego.org','animego.me'} or not re.fullmatch(r'/player/(?:videos/)?\d+',parts.path):
        raise SourceError('Выбор озвучки разрешён только на опубликованной странице AnimeGO.')
    return urlunsplit((parts.scheme,parts.netloc,parts.path,urlencode(params),'')),identity,player


def cvh_choices(url,http):
    from anime_dl_core.players.cvh import CvhPlayer
    parsed=CvhPlayer.parse_url(url)
    if not parsed.get('cvh_id'):return []
    text,_,_=http.document(CVH_API+'/playlist?'+urlencode({'pub':'747','aggr':'mali','id':parsed['cvh_id']}),headers={'Referer':'https://animego.org/'})
    import json
    rows=CvhPlayer._parse_playlist(json.loads(text),parsed['cvh_id'])
    groups={}
    for row in rows:
        if not row.video_id.isdigit() or not 1<=row.season<=1000 or not 1<=row.episode<=10000:continue
        # voiceType keeps subtitles distinct even if the studio name is identical.
        key=(row.studio or '',row.voice_type or '')
        group=groups.setdefault(key,[])
        group.append({'number':row.episode,'season':row.season,'url':CVH_API+'/video/'+row.video_id,'title':'Серия '+str(row.episode)})
    return [choice(studio,url,identity='cvh:'+parsed['cvh_id']+':'+studio+':'+kind,kind=kind,player='CVH',episodes=entries)
            for (studio,kind),entries in groups.items()]


def group_voices(inspections):
    groups={}
    for source in inspections:
        for voice in source.get('dubs',[]):
            label=voice['name']
            if not voice.get('named',True) or re.search(r'^(?:неизвестн|unknown|название перевода не указано|озвучка не указана|(?:серия|episode)\s*\d)',label,re.I):continue
            kind=translation_kind(label) if voice.get('kind') in {None,'','voice'} else voice['kind']
            language=voice_language(label,voice.get('language') or 'und')
            name_key=normalized_studio(label)
            old_key=(re.sub(r'[\W_]+','',unicodedata.normalize('NFKC',label).casefold()),kind,language)
            if name_key=='anilibria' and language=='und':language='ru'
            if not voice.get('named',True):
                name_key=source['url']+voice['url'];old_key=(name_key,kind,old_key[2])
            key=(name_key,kind,language)
            identifier=hashlib.sha256(repr(key).encode()).hexdigest()[:24]
            group=groups.setdefault(key,{'id':identifier,'name':label,'kind':kind,'language':language,'variants':[]})
            legacy=hashlib.sha256(repr(old_key).encode()).hexdigest()[:24]
            if legacy!=identifier and legacy not in group.setdefault('aliases',[]):group['aliases'].append(legacy)
            if kind=='original':
                previous=hashlib.sha256(repr((old_key[0],'voice',old_key[2])).encode()).hexdigest()[:24]
                if previous not in group.setdefault('aliases',[]):group['aliases'].append(previous)
            variant={**voice,'sourceUrl':source['url'],'sourceTitle':source.get('title',''),
                     'provider':source.get('provider','public'),'providerName':source.get('providerName') or source.get('provider','public')}
            variant['id']=hashlib.sha256((variant['sourceUrl']+'|'+voice['url']+'|'+voice['id']).encode()).hexdigest()[:24]
            if not any(v['id']==variant['id'] for v in group['variants']):group['variants'].append(variant)
    return sorted(groups.values(),key=lambda g:(g['kind'],g['name'].casefold()))


def inspect_catalog(original,text,final,http,*,dub_url=None,season=None,provider='public',provider_name='',state=None):
    from site_adapters import player_choices
    from source_parser import parse_page, episode_number
    page=parse_page(text,final)
    state=state if state is not None else {}
    initial=[(text,final,None,0)]
    # AnimeGO's public player page, not a fabricated list of N episode URLs.
    if provider=='animego':
        match=re.search(r'-(\d+)/?$',urlsplit(final).path)
        if match:initial.append((None,urljoin(final,'/player/'+match[1]),final,1))
    pending=state.setdefault('pending',initial);seen=state.setdefault('seen',set())
    choices=state.setdefault('choices',[]);episodes=state.setdefault('episodes',list(page.episodes))
    seasons=state.setdefault('seasons',[]);diagnostics=state.setdefault('diagnostics',[]);choice_seen=state.setdefault('choice_seen',set())
    processed=0
    while pending and processed<128:
        if getattr(http,'deadline',None) and time.monotonic()>=http.deadline:break
        document,url,referer,depth=pending.pop(0)
        if url in seen:continue
        seen.add(url);processed+=1
        if '/cdn-iframe/' in url:
            try:
                for item in cvh_choices(url,http):
                    # An exact video endpoint is the selector; each translation has its own IDs.
                    item['url']=item['episodes'][0]['url']
                    if item['id'] not in choice_seen:choices.append(item);choice_seen.add(item['id'])
            except Exception:
                if getattr(http,'deadline',None) and time.monotonic()>=http.deadline:
                    pending.insert(0,(document,url,referer,depth));seen.discard(url);break
                diagnostics.append({'player':'CVH','status':'unavailable'})
            continue
        try:
            if document is None:document,url,_=http.document(url,headers={'Referer':referer} if referer else None)
            current=parse_page(document,url)
        except SourceError:
            if getattr(http,'deadline',None) and time.monotonic()>=http.deadline:
                pending.insert(0,(document,url,referer,depth));seen.discard(url);break
            diagnostics.append({'player':player_name(url),'status':'unavailable'});continue
        from ua_players import is_playerjs, is_collaps, playerjs_choices, collaps_choices, is_ua_trailer
        if is_playerjs(url) or is_collaps(url):
            # Ukrainian Playerjs players and Collaps publish every dub and episode in the embed.
            for item in (collaps_choices(url,document) if is_collaps(url) else playerjs_choices(url,document)):
                item.setdefault('referer',referer or url)
                key=(item['url'],item['name'],item.get('kind'))
                if key not in choice_seen:choices.append(item);choice_seen.add(key)
            continue
        if provider=='anilibria' and current.episodes and re.search(r'/anime/releases/release/[a-zA-Z0-9_-]+',urlsplit(url).path):
            base_url=re.match(r'(https://[^/]+/anime/releases/release/[a-zA-Z0-9_-]+)',url)[1]
            current.episodes=[{**entry,'url':base_url+'/episodes/'+str(entry['number'])} for entry in current.episodes]
            current.streams=[]
        published=animego_episode_pages(document,url)
        buttons=animego_buttons(document,url)
        current_choices,current_seasons=player_choices(document,url)
        if season is not None and player_name(url)=='Alloha (динамический)':
            current_choices,current_seasons=alloha_choices(document,url,season=season)
        seasons.extend(current_seasons)
        if not episodes and current.episodes:episodes=current.episodes
        for item in buttons:
            if item['player'].casefold()=='cvh' or '/cdn-iframe/' in item['url']:
                pending.append((None,item['url'],url,depth+1));continue
            # Resolve each episode's own button at download time; never reuse episode one's stream.
            item['episodes']=[{**entry,'url':relay_url(entry['url'],item),'availability':'check_on_download'} for entry in published]
            if published:item['url']=relay_url(url,item)
            item['referer']=url
            current_choices.append(item)
        for value in current_choices:
            item=value if 'player' in value else choice(value['name'],value['url'],identity=value['id'],kind=value.get('kind',''))
            item.setdefault('referer', (referer or url) if is_alloha_player(url) else url)
            key=(item['url'],item['name'],item.get('kind'))
            if key not in choice_seen:choices.append(item);choice_seen.add(key)
        # Report direct/public single-player variants even when the page has no translation name.
        if not current_choices and not buttons and (current.streams or current.episodes and player_name(url) in {'Kodik','Aniboom','AniLiberty','Animedia','VK Video','Jut.su'}):
            item=choice('',url,episodes=current.episodes or [{'number':episode_number(url) or 1,'url':url}])
            if item['url'] not in choice_seen:choices.append(item);choice_seen.add(item['url'])
        if not current_choices and player_name(url)=='Alloha (динамический)':
            choices.append(choice('',url,player='Alloha (динамический)',episodes=[{'number':1,'url':url,'title':'Опубликованный iframe'}]))
        # Світ Дорам states every dub and episode itself; its other frames are not players.
        if provider=='doramyworld' and current_choices:current.players=[]
        if depth<8:
            for child in current.players:
                if (urlsplit(child).hostname or '').endswith(('youtube.com','youtu.be','youtube-nocookie.com')):continue
                if is_ua_trailer(child):continue
                pending.append((None,child,url,depth+1))
        elif any(child not in seen for child in current.players):
            diagnostics.append({'status':'unavailable','message':'Слишком глубокая цепочка вложенных страниц; список переводов неполный.'})
    # A selected variant must still be published by this source, including nested players.
    selected=next((item for item in choices if item['url']==dub_url),None) if dub_url else None
    if selected is None and dub_url and season is not None and player_name(dub_url)=='Alloha (динамический)':
        # A season change keeps the exact published film tokens and translation;
        # only the season/episode selectors may differ from the original choice.
        def same_voice(target):
            parts=urlsplit(target)
            return parts.scheme,parts.netloc,parts.path,sorted((k,v) for k,v in parse_qsl(parts.query) if k not in {'season','episode'})
        selected=next((item for item in choices if item.get('player')=='Alloha' and same_voice(item['url'])==same_voice(dub_url)),None)
    if dub_url and selected is None and not pending:raise SourceError('Выбранная озвучка больше не найдена на странице. Обнови список.')
    if selected:
        episodes=selected.get('episodes') or []
        if not episodes:
            selected_text,selected_final,_=http.document(selected['url'],headers={'Referer':selected.get('referer') or final})
            selected_page=parse_page(selected_text,selected_final)
            episodes=selected_page.episodes
            if not episodes and (selected_page.streams or re.search(r'/video/',urlsplit(selected_final).path)):
                episodes=[{'number':episode_number(selected_final) or 1,'title':'Видео','url':selected_final}]
            _,selected_seasons=player_choices(selected_text,selected_final)
            if selected_seasons:seasons=selected_seasons
    if not episodes and page.streams:episodes=[{'number':episode_number(final) or 1,'url':final}]
    for entry in episodes:
        published_season=re.search(r'/(?:season|sezon|tv)[-_/](\d+)',urlsplit(entry['url']).path,re.I)
        entry.setdefault('season',int(published_season[1]) if published_season else season or 1)
    # Preserve distinct translated episode links. Only exact duplicates collapse.
    episodes=list({(e.get('season',1),e['number'],e['url']):e for e in episodes}.values())
    season_values={int(e['number']):e for e in seasons}
    for voice in choices:
        for entry in voice.get('episodes',[]):
            number=entry.get('season')
            if number:season_values.setdefault(number,{'number':number,'name':'Сезон '+str(number),'url':None})
    if provider=='softbox':
        # A Russian site: Kodik's list there names studios without a language.
        for item in choices:
            if item['language']=='und' and item['kind']!='original':item['language']=voice_language(item['name'],'ru')
    soup=BeautifulSoup(text,'html.parser')
    heading=soup.select_one('h1')
    if heading and heading.get_text(' ',strip=True):page.title=heading.get_text(' ',strip=True)[:300]
    if provider=='jutsu':
        page.title=re.sub(r'^Смотреть\s+','',page.title,flags=re.I)
        page.title=re.sub(r'\s+все серии(?: и сезоны)?\s*$','',page.title,flags=re.I)
    original_selector = {'eneyida': '.full_header-subtitle',
                         'uaserials': '[itemprop="alternativeHeadline"]',
                         'doramyworld': '.project-info-list .item .value',
                         'softbox': '.sb-story__orig'}.get(provider)
    original = soup.select_one(original_selector) if original_selector else None
    page_aliases = [original.get_text(' ', strip=True)[:300]] if original else []
    ids={}
    for namespace,expression in [('mal',r'myanimelist\.net/anime/(\d+)'),('shikimori',r'shikimori\.(?:one|io|me)/animes/(?:[a-z])?(\d+)')]:
        found={re.search(expression,a.get('href',''))[1] for a in soup.select('a[href]') if re.search(expression,a.get('href',''))}
        if len(found)==1:ids[namespace]=next(iter(found))
    # Shikimori anime IDs use the MAL namespace.
    if ids.get('shikimori') and not ids.get('mal'):ids['mal']=ids['shikimori']
    year=None
    for node in soup.select('[data-year], .year, .amd-meta a[href*="/anime/god/"], .fmeta a[href*="/xfsearch/year/"], .sb-facts a[href*="/xfsearch/year/"], .project-info-list a[href*="/date/"], [itemprop="datePublished"], meta[property="video:release_date"], meta[property="og:release_date"]'):
        value=node.get('data-year') or node.get('content') or node.get_text(' ',strip=True)
        matched=re.search(r'\b((?:19|20)\d{2})\b',value)
        if matched:year=int(matched[1]);break
    if year is None:
        for node in soup.select('li, tr, dt, p, .info-item, .finfo-item'):
            value=node.get_text(' ',strip=True)
            matched=re.fullmatch(r'(?:Год(?:\s+(?:выхода|выпуска))?|Year)\s*:?\s*((?:19|20)\d{2})(?:\s*г\.?)?',value,re.I)
            if matched:year=int(matched[1]);break
    if year is None and original_selector:
        meta_title = soup.select_one('meta[property="og:title"]')
        match = re.search(r'\b((?:19|20)\d{2})\s+(?:дивитися\s+)?українською\b',
                          meta_title.get('content', '') if meta_title else '', re.I)
        if match:
            year = int(match[1])
    releases=[{'date':e.get('datetime'),'label':e.parent.get_text(' ',strip=True)[:180]} for e in soup.select('.episode time[datetime], .release time[datetime], .schedule time[datetime], [data-episode] time[datetime]')][:100]
    state['episodes']=episodes;state['seasons']=seasons
    report_diagnostics=list(diagnostics)
    if pending:report_diagnostics.append({'status':'incomplete','message':'Проверка не завершена; оставшиеся плееры не считаются отсутствующими.'})
    complete=not pending and not any(d.get('status')=='unavailable' for d in diagnostics)
    import copy
    return copy.deepcopy({'provider':provider,'providerName':provider_name,'title':page.title,'aliases':page_aliases,'url':final,'dubs':choices,'complete':complete,'pending':bool(pending),'scannedPages':len(seen),
            'seasons':sorted(season_values.values(),key=lambda e:e['number']),'episodes':episodes,'releases':releases,
            'available':bool(episodes or choices),'diagnostics':report_diagnostics,'ids':ids,'year':year})
