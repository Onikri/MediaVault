"""East Asian live-action series («дорамы») from TVmaze's open show index.

TVmaze publishes every show in numbered pages of up to 250 (CC BY-SA 4.0). A
weekly walk keeps the scripted series of Korea, Japan, China, Taiwan, Hong Kong
and Thailand, without anime. TVmaze has no Russian names and no Kinopoisk ids,
which the players need, so each show is completed from two places:

* Wikidata, by the TVmaze and IMDb ids the item itself states;
* the Kinobox search, accepted only when the entry is a series of the same
  country and year and carries the same name or the same premiere date.

Answers of the slow Kinobox search are kept in a small file of their own, so a
weekly walk does not ask again about the shows it already knows."""
import html, os, re, sqlite3, time
from datetime import date
from functools import lru_cache
from pathlib import Path
import requests
from source_parser import SourceError, SourceRateLimitError, SourceTemporaryError

COUNTRIES = {'KR': 'Корея Южная', 'JP': 'Япония', 'CN': 'Китай', 'TW': 'Тайвань', 'HK': 'Гонконг', 'TH': 'Таиланд'}
CHINESE = {'CN', 'TW', 'HK'}
# Streaming channels without a country are placed by the language of the show.
LANGUAGES = {'Korean': 'KR', 'Japanese': 'JP', 'Chinese': 'CN', 'Mandarin': 'CN', 'Cantonese': 'HK', 'Thai': 'TH'}
ANIMATED = {'аниме', 'мультфильм', 'анимация', 'anime', 'animation', 'cartoon'}
NOT_DRAMA = ANIMATED | {'реальное тв', 'ток-шоу', 'игра', 'новости', 'документальный', 'концерт', 'церемония'}
STATES = {'Running': 'ongoing', 'Ended': 'released', 'In Development': 'anons'}
ROOT = 'https://api.tvmaze.com/shows'
KINOBOX = 'https://fbphdplay.top/api/movies'
STEP = 8
SHEETS = 4
SPACING = 2.0
_quiet_until = 0.0


def is_dorama(row):
    """The section rule for any catalogue row: a live-action series of these countries."""
    if row.get('kind') != 'tv':
        return False
    labels = lambda field: {str(value).casefold() for value in row.get(field) or [] if isinstance(value, str)}
    places = {name.casefold() for name in COUNTRIES.values()} | {'южная корея'}
    return bool(labels('tags') & places) and not (labels('genres') | labels('tags')) & NOT_DRAMA


def country(show):
    for channel in (show.get('network'), show.get('webChannel')):
        code = ((channel or {}).get('country') or {}).get('code')
        if code:
            return code if code in COUNTRIES else ''
    return LANGUAGES.get(show.get('language') or '', '')


def wanted(show):
    genres = show.get('genres') or []
    return (show.get('type') == 'Scripted' and bool(show.get('name')) and bool(country(show))
            and 'Anime' not in genres and 'Adult' not in genres)


@lru_cache(maxsize=2)
def _sheet(number, hour):
    try:
        response = requests.get(ROOT, params={'page': number}, timeout=(6, 20), headers={'User-Agent': 'catalogue-indexer/1.0'})
        if response.status_code == 404:
            return None
        if response.status_code == 429:
            raise SourceRateLimitError(30)
        response.raise_for_status()
        shows = response.json()
    except (requests.RequestException, ValueError):
        raise SourceTemporaryError('TVmaze сейчас не отвечает') from None
    if not isinstance(shows, list):
        raise SourceError('TVmaze вернул неизвестный формат')
    return tuple(show for show in shows if isinstance(show, dict) and wanted(show))


def sheet(number):
    """Shows of one index page, or None past the last page (TVmaze answers 404)."""
    return _sheet(number, int(time.time()) // 3600)


def wikidata(shows):
    """{TVmaze id: facts} stated by Wikidata; empty when it does not answer."""
    known = {str(show['id']): show for show in shows}
    by_imdb = {imdb: key for key, show in known.items() if re.fullmatch(r'tt\d{7,12}', imdb := str((show.get('externals') or {}).get('imdb') or ''))}
    quoted = lambda values: ' '.join('"' + value + '"' for value in values)
    parts = ['{VALUES ?tvmaze {' + quoted(known) + '} ?item wdt:P8600 ?tvmaze.}']
    if by_imdb:
        parts.append('{VALUES ?imdb {' + quoted(by_imdb) + '} ?item wdt:P345 ?imdb.}')
    query = ('SELECT ?item ?tvmaze ?imdb ?kinopoisk ?ru ?uk WHERE {' + ' UNION '.join(parts) +
             ' OPTIONAL{?item wdt:P2603 ?kinopoisk}'
             ' OPTIONAL{?item rdfs:label ?ru FILTER(lang(?ru)="ru")}'
             ' OPTIONAL{?item rdfs:label ?uk FILTER(lang(?uk)="uk")}} LIMIT 400')
    try:
        response = requests.post('https://query.wikidata.org/sparql', data={'query': query}, timeout=(6, 30),
                                 headers={'Accept': 'application/sparql-results+json', 'User-Agent': 'catalogue-indexer/1.0'})
        response.raise_for_status()
        rows = response.json()['results']['bindings']
    except (requests.RequestException, ValueError, KeyError):
        return {}
    facts = {}
    for row in rows:
        value = lambda name: str((row.get(name) or {}).get('value') or '')
        key = value('tvmaze') or by_imdb.get(value('imdb'))
        if key not in known:
            continue
        entry = facts.setdefault(key, {})
        for name, found in (('wikidata', value('item').rsplit('/', 1)[-1]), ('kinopoisk', value('kinopoisk')), ('ru', value('ru')), ('uk', value('uk'))):
            if found:
                entry.setdefault(name, found)
    return facts


def _titles(item):
    title = item.get('title') or {}
    return [value for value in (title.get('russian'), title.get('original')) if isinstance(value, str) and value]


def kinobox(show, pause=time.sleep):
    """{'kinopoisk','ru','original'} of the same series, {} when there is none."""
    from metadata_catalog import get_json
    from title_identity import normalized
    premiere = str(show.get('premiered') or '')[:10]
    if not re.fullmatch(r'\d{4}-\d\d-\d\d', premiere):
        return {}
    code = country(show)
    places = {COUNTRIES[value] for value in (CHINESE if code in CHINESE else {code})} | ({'Южная Корея'} if code == 'KR' else set())
    data = get_json(KINOBOX + '/search', params={'query': show['name'][:160]})
    found = []
    for item in ((data or {}).get('data') or {}).get('items') or []:
        if (item.get('type') == 'Series' and re.fullmatch(r'\d{1,9}', str(item.get('id') or ''))
                and places & {value.get('name') for value in item.get('countries') or [] if isinstance(value, dict)}
                and abs(int(item.get('year') or 0) - int(premiere[:4])) <= 1):
            found.append(item)
    same = [item for item in found if normalized(show['name']) in {normalized(value) for value in _titles(item)}]
    chosen = same[0] if len(same) == 1 else None
    if chosen is None and found:
        # Another spelling of the name: only the same premiere day proves it.
        pause(SPACING)
        # The card arrives as {movie: …} or {data: …}, with or without a second wrapper.
        detail = get_json(KINOBOX + '/' + str(found[0]['id'])) or {}
        for wrapper in ('data', 'movie'):
            detail = detail[wrapper] if isinstance(detail.get(wrapper), dict) else detail
        try:
            apart = abs((date.fromisoformat(str(detail.get('releaseDate'))[:10]) - date.fromisoformat(premiere)).days)
        except ValueError:
            apart = 999
        chosen = found[0] if apart <= 1 else None
    if chosen is None:
        return {}
    title = chosen.get('title') or {}
    return {'kinopoisk': str(chosen['id']), 'ru': title.get('russian') or '', 'original': title.get('original') or ''}


class Memory:
    """Kinobox answers by TVmaze id, kept between weekly walks."""
    def __init__(self, path=None):
        path = path or Path(os.getenv('DATA_DIR', '/data')) / 'catalogue-doramas.sqlite'
        self.db = sqlite3.connect(path, timeout=20)
        self.db.execute('CREATE TABLE IF NOT EXISTS names(id TEXT PRIMARY KEY,kinopoisk TEXT NOT NULL,ru TEXT NOT NULL,original TEXT NOT NULL,checked INTEGER NOT NULL)')

    def read(self, show, now):
        """The stored answer, or None when Kinobox should be asked."""
        row = self.db.execute('SELECT kinopoisk,ru,original,checked FROM names WHERE id=?', (str(show['id']),)).fetchone()
        if not row:
            return None
        fresh = str(show.get('premiered') or '9999')[:4] >= str(date.today().year - 1)
        if not row[0] and now - row[3] > (14 if fresh else 90) * 86400:
            return None
        return {'kinopoisk': row[0], 'ru': row[1], 'original': row[2]} if row[0] else {}

    def write(self, show, answer, now):
        with self.db:
            self.db.execute('INSERT OR REPLACE INTO names VALUES(?,?,?,?,?)', (str(show['id']), answer.get('kinopoisk', ''), answer.get('ru', ''), answer.get('original', ''), int(now)))

    def close(self):
        self.db.close()


def complete(shows, memory, pause=time.sleep):
    """Russian names and Kinopoisk ids of a slice of shows."""
    global _quiet_until
    facts = wikidata(shows)
    for show in shows:
        entry = facts.setdefault(str(show['id']), {})
        if entry.get('kinopoisk') and entry.get('ru'):
            continue
        answer = memory.read(show, time.time())
        if answer is None and time.monotonic() >= _quiet_until:
            try:
                answer = kinobox(show, pause)
                memory.write(show, answer, time.time())
            except (SourceError, requests.RequestException, ValueError, TypeError):
                # The players use the same service: leave it alone for a while.
                _quiet_until = time.monotonic() + 900
            pause(SPACING)
        for name, value in (answer or {}).items():
            if value:
                entry.setdefault(name, value)
    return facts


def row(show, facts):
    name = show['name'].strip()
    text = html.unescape(re.sub(r'<[^>]+>', ' ', show.get('summary') or ''))
    imdb = str((show.get('externals') or {}).get('imdb') or '')
    year = str(show.get('premiered') or '')[:4]
    image = show.get('image') or {}
    return {
        'id': f"tvmaze:{show['id']}", 'provider': 'tvmaze', 'providerId': str(show['id']), 'kind': 'tv',
        'title': facts.get('ru') or name,
        'titles': {'en': name, **{key: facts[key] for key in ('ru', 'uk') if facts.get(key)}},
        'aliases': list(dict.fromkeys(value for value in (name, facts.get('ru'), facts.get('original')) if value)),
        'ids': {**({'imdb': imdb} if re.fullmatch(r'tt\d{7,12}', imdb) else {}),
                **{key: facts[key] for key in ('kinopoisk', 'wikidata') if facts.get(key)}},
        'genres': show.get('genres') or [], 'tags': [COUNTRIES[country(show)]],
        'year': int(year) if year.isdigit() else None, 'startDate': show.get('premiered') or '', 'endDate': show.get('ended') or '',
        'status': STATES.get(show.get('status'), ''), 'score': (show.get('rating') or {}).get('average'), 'popularity': show.get('weight'),
        'cover': image.get('original') or image.get('medium') or '', 'description': ' '.join(text.split()),
        'sourceUrl': str(show.get('url') or '').replace('http://', 'https://', 1),
    }


def catalogue(cursor, *, memory=None, pause=time.sleep):
    number, after = int(cursor.get('sheet', 0)), int(cursor.get('after', 0))
    for _ in range(SHEETS):
        shows = sheet(number)
        if shows is None:
            return {'rows': [], 'next': None}
        rest = sorted((show for show in shows if show['id'] > after), key=lambda show: show['id'])
        if rest:
            break
        number, after = number + 1, 0
    if not rest:
        return {'rows': [], 'next': {'sheet': number, 'after': 0}, 'emptySpan': True}
    part = rest[:STEP]
    own = memory is None
    memory = memory or Memory()
    try:
        facts = complete(part, memory, pause)
    finally:
        if own:
            memory.close()
    following = {'sheet': number, 'after': part[-1]['id']} if len(rest) > STEP else {'sheet': number + 1, 'after': 0}
    return {'rows': [row(show, facts.get(str(show['id']), {})) for show in part], 'next': following}
