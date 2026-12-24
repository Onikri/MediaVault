"""Veoveo: the open player Kinobox lists for films and series.

The player's page reads one public JSON list of episodes. An episode publishes
one or more files, in one of three forms:

* an HLS master whose audio renditions are the dubs, labelled
  «03. Многоголосый. LostFilm (RUS)»;
* `parsed.json` pointing at an HLS master of a single dub named by the file;
* a plain MP4 of a single, usually unnamed dub.

Stored episode links are the public embed (without its token) plus mv_*
selectors. The numbering of audio tracks differs between episodes, so a dub is
selected by its label and language, never by its position; an episode that does
not carry the chosen dub is refused instead of playing another one. Signed
media links are read again for every playback and never stored.
"""
import json
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from source_parser import SourceError, playback_headers, public_url
from ua_players import selector_url, split_selectors

LANGUAGES = {'RUS': 'ru', 'UKR': 'uk', 'ENG': 'en', 'KOR': 'ko', 'JPN': 'ja', 'CHI': 'zh', 'ZHO': 'zh', 'GER': 'de', 'DEU': 'de',
             'FRE': 'fr', 'FRA': 'fr', 'SPA': 'es', 'ITA': 'it', 'POL': 'pl', 'POR': 'pt', 'TUR': 'tr', 'HIN': 'hi', 'THA': 'th'}
SPOKEN = {'ru': 'Русский', 'uk': 'Украинский', 'en': 'Английский', 'ko': 'Корейский', 'ja': 'Японский', 'zh': 'Китайский', 'de': 'Немецкий',
          'fr': 'Французский', 'es': 'Испанский', 'it': 'Итальянский', 'pl': 'Польский', 'pt': 'Португальский', 'tr': 'Турецкий',
          'hi': 'Хинди', 'th': 'Тайский'}
# Words that say how a track was voiced, not who voiced it.
MANNER = re.compile(r'(?:профессиональный|любительский|закадровый|многоголосый|двухголосый|одноголосый|авторский|дубляж|дублированный|'
                    r'оригинал|стандартная|track\s*\d+|трек\s*\d+|default|субтитры)', re.I)
CODEC = re.compile(r'\s*\b(?:E?AC-?3|DTS|AAC)\b\.?\s*$', re.I)
# A file is often titled after its first audio track («Track 5 AC3», «01. Дубляж (RUS)»): that is not a dub's name.
UNNAMED = re.compile(r'(?:|оригинал|original|default|track\s*\d+\b.*|\d+\.\s.*|.*\((?-i:[A-Z]{3})\).*)', re.I)
SAMPLED_SEASONS = 6


def is_veoveo(url):
    parts = urlsplit(url)
    return parts.path == '/balancer-api/iframe' and bool(re.fullmatch(r'\d{1,10}', parse_qs(parts.query).get('movie_id', [''])[0]))


def embed_url(url):
    """The public embed of a title, without the referring site's token."""
    parts = urlsplit(url)
    return f'https://{parts.hostname}{parts.path}?movie_id={parse_qs(parts.query)["movie_id"][0]}'


def _json(http, url, embed):
    text, final, _ = http.document(url, headers={'Referer': embed})
    try:
        return json.loads(text), final
    except ValueError:
        raise SourceError('Плеер Veoveo вернул неизвестный формат.') from None


def episodes(embed, http):
    """[{season, episode, title, files: [{name, url, form}]}] in viewing order."""
    parts = urlsplit(embed)
    movie = parse_qs(parts.query)['movie_id'][0]
    rows, _ = _json(http, f'https://{parts.hostname}/balancer-api/proxy/playlists/catalog-api/episodes?content-id={movie}', embed)
    if not isinstance(rows, list):
        raise SourceError('Плеер Veoveo вернул неизвестный формат.')
    result = []
    for row in rows:
        season, number = ((row.get('season') or {}).get('order'), row.get('order')) if isinstance(row, dict) else (None, None)
        if not isinstance(season, int) or not isinstance(number, int):
            continue
        files = []
        for variant in row.get('episodeVariants') or []:
            url = str((variant or {}).get('filepath') or '')
            form = {'m3u8': 'hls', 'mp4': 'mp4', 'json': 'json'}.get(urlsplit(url).path.rsplit('.', 1)[-1].lower())
            if form and url.startswith('https://'):
                files.append({'name': ' '.join(str(variant.get('title') or '').split())[:120], 'url': url, 'form': form})
        if files:
            result.append({'season': season, 'episode': number, 'title': ' '.join(str(row.get('title') or '').split())[:200], 'files': files})
    return sorted(result, key=lambda row: (row['season'], row['episode']))


def track(label):
    """{'key','name','language'} of an audio label, None for one browsers cannot play."""
    text = ' '.join(str(label or '').split())
    if re.search(r'\b(?:E?AC-?3|DTS)\b', text, re.I):
        return None
    code = re.search(r'\(([A-Z]{3})\)', text)
    language = LANGUAGES.get(code[1], 'und') if code else 'und'
    text = re.sub(r'^\d+\.\s*', '', re.sub(r'\s*\([A-Z]{3}\)', '', text)).strip()
    words = [part.strip() for part in re.split(r'\.\s+', text) if part.strip(' .')]
    studio = '. '.join(part for part in words if not MANNER.fullmatch(part.strip(' .')))
    manner = next((part.strip(' .') for part in words if MANNER.fullmatch(part.strip(' .'))), '')
    spoken = SPOKEN.get(language, '')
    if studio:
        name = studio
    elif re.match(r'оригинал', manner, re.I):
        name = 'Оригинал' + (f' ({spoken.casefold()})' if spoken else '')
    elif re.match(r'дубл', manner, re.I):
        name = (spoken + ' дубляж').strip().capitalize()
    elif re.search(r'голосый', manner, re.I):
        name = (spoken + ' ' + manner.casefold()).strip().capitalize()
    else:
        name = spoken and ('Хинди' if language == 'hi' else spoken[:-2] + 'ая') + ' озвучка'
    if not name:
        return None
    return {'key': re.sub(r'[\W_]+', '', name.casefold()) + ':' + language, 'name': name, 'language': language}


def tracks(manifest):
    """Playable dubs of an HLS master: {key: (index among its audio names, track)}."""
    names, found = [], {}
    for line in manifest.splitlines():
        if line.startswith('#EXT-X-MEDIA') and 'TYPE=AUDIO' in line:
            name = re.search(r'NAME="([^"]*)"', line)
            if name and name[1] not in names:
                names.append(name[1])
    for index, name in enumerate(names):
        value = track(name)
        # Two unnamed voices of one language cannot be told apart between
        # episodes: the first one stands for them.
        if value and value['key'] not in found:
            found[value['key']] = (index, value)
    return found


def _balancer_name(names):
    """The dub of a title whose only file is unnamed, when the balancer states exactly one."""
    values = []
    for name in names:
        language, _, rest = CODEC.sub('', ' '.join(str(name or '').split())).rstrip('. ').partition('.')
        code = next((code for code, short in LANGUAGES.items() if SPOKEN.get(short, '').casefold() == language.strip().casefold()), '')
        if code:
            values.append(track(f'{rest.strip()} ({code})' if rest.strip() else f'({code})'))
    values = [value for value in values if value]
    return values[0] if len(values) == 1 == len(names) else None


def choices(url, http, *, names=(), film=False):
    """(dubs, seasons) of a title for discovery."""
    from player_catalog import choice, voice_language
    embed = embed_url(url)
    rows = episodes(embed, http)
    voices = {}

    def add(key, name, language, row):
        voice = voices.setdefault(key, {'name': name, 'language': language, 'episodes': []})
        number = 1 if film else row['episode']
        if any(item['season'] == (1 if film else row['season']) and item['number'] == number for item in voice['episodes']):
            return
        voice['episodes'].append({'number': number, 'season': 1 if film else row['season'],
                                  'url': selector_url(embed, mv_voice=key, mv_season=row['season'], mv_episode=row['episode']),
                                  'title': 'Фильм' if film else row['title'] or 'Серия ' + str(row['episode'])})

    seasons = {}
    for row in rows:
        seasons.setdefault(row['season'], []).append(row)
    masters = {}
    for season, items in list(seasons.items())[:SAMPLED_SEASONS]:
        first = next(((file, row) for row in items for file in row['files'] if file['form'] == 'hls' and UNNAMED.fullmatch(file['name'])), None)
        if not first:
            continue
        try:
            text, _, _ = http.document(first[0]['url'], headers={'Referer': embed})
        except SourceError:
            continue
        masters[season] = tracks(text)
    single = _balancer_name(names) if not masters else None
    for row in rows:
        for file in row['files']:
            if not UNNAMED.fullmatch(file['name']):
                add('file:' + file['name'], file['name'], voice_language(file['name'], 'ru'), row)
            elif file['form'] == 'hls':
                for key, (_, value) in masters.get(row['season'], {}).items():
                    add(key, value['name'], value['language'], row)
            elif single:
                add('only', single['name'], single['language'], row)
    dubs = [choice(voice['name'], voice['episodes'][0]['url'], identity='veoveo:' + embed + ':' + key, player='Veoveo',
                   language=voice['language'], episodes=voice['episodes']) for key, voice in voices.items()]
    numbers = [] if film else sorted({item['season'] for voice in voices.values() for item in voice['episodes']})
    return dubs, [{'number': number, 'name': 'Сезон ' + str(number)} for number in numbers]


def stream(url, http):
    """The selected dub of the selected episode, read afresh: a resolver stream."""
    embed, selected = split_selectors(url)
    key = selected.get('mv_voice', '')
    row = next((row for row in episodes(embed, http)
                if str(row['season']) == selected.get('mv_season') and str(row['episode']) == selected.get('mv_episode')), None)
    if not row:
        raise SourceError('Выбранная серия больше не опубликована в плеере.')
    headers = playback_headers({'Referer': embed})
    for file in row['files']:
        named = not UNNAMED.fullmatch(file['name'])
        if (key != 'file:' + file['name']) if named else key.startswith('file:'):
            continue
        if file['form'] == 'json':
            value, final = _json(http, file['url'], embed)
            sources = value.get('sources') if isinstance(value, dict) else None
            target = next((str(item.get('link') or '') for item in sources or [] if isinstance(item, dict) and item.get('link')), '')
            if target:
                return {'url': public_url(urljoin(final, target), resolve_dns=False), 'type': 'hls', 'quality': None, 'headers': headers}
        elif file['form'] == 'mp4':
            if named or key == 'only':
                return {'url': file['url'], 'type': 'mp4', 'quality': None, 'headers': headers}
        elif named:
            return {'url': file['url'], 'type': 'hls', 'quality': None, 'headers': headers}
        else:
            text, _, _ = http.document(file['url'], headers=headers)
            found = tracks(text).get(key)
            if found:
                return {'url': file['url'], 'type': 'hls', 'quality': None, 'audio': found[0], 'headers': headers}
    raise SourceError('В этой серии нет выбранной озвучки. Выбери другую.')
