"""Two dorama sites: Світ Дорам (Ukrainian) and SoftBox (Russian).

Світ Дорам has an ordinary search page; its title page publishes every dub and
episode as JSON of Ashdi players. SoftBox asks crawlers not to use its search,
so titles are found in the sitemap it publishes for them: the address of a page
is the transliterated Russian name. An address only proposes a page — the name
and the year on the page itself still decide (source_discovery).
"""
import json
import re
import threading
import time
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from source_parser import PublicHttp, SourceError, public_url

SITEMAP = 'https://softbox.club/news_pages.xml'
KEEP, RETRY = 12 * 3600, 600
LETTERS = dict(zip('абвгдеёжзийклмнопрстуфхцчшщъыьэюя', (
    'a', 'b', 'v', 'g', 'd', 'e', 'e', 'zh', 'z', 'i', 'j', 'k', 'l', 'm', 'n', 'o', 'p', 'r', 's', 't', 'u', 'f', 'h', 'c', 'ch', 'sh',
    'sch', '', 'y', '', 'je', 'ju', 'ja')))
_lock = threading.Lock()
_pages = {'until': 0.0, 'slugs': {}}


def slug(name):
    """The address DataLife Engine gives a page of this Russian name."""
    text = ''.join(LETTERS.get(char, char) for char in str(name or '').casefold())
    return re.sub(r'-{2,}', '-', re.sub(r'[^a-z0-9-]', '', re.sub(r'\s+', '-', text.strip()))).strip('-')


def pages():
    """{slug: [page URLs]} of SoftBox, read from its sitemap twice a day."""
    with _lock:
        if _pages['until'] > time.monotonic():
            return _pages['slugs']
        http = PublicHttp(timeout=(4, 10), deadline=time.monotonic() + 14)
        try:
            text, _, _ = http.document(SITEMAP)
            found = {}
            for url, name in re.findall(r'<loc>\s*(https://softbox\.club/\d{1,9}-([a-z0-9-]{1,200})\.html)\s*</loc>', text):
                found.setdefault(name, []).append(url)
            if not found:
                raise SourceError('SoftBox опубликовал пустую карту сайта.')
            _pages.update(until=time.monotonic() + KEEP, slugs=found)
        except SourceError:
            # An older list still names real pages; a site that is down is left alone for a while.
            _pages['until'] = time.monotonic() + RETRY
            if not _pages['slugs']:
                raise
        finally:
            http.close()
        return _pages['slugs']


def search_softbox(query):
    name = ' '.join(str(query or '').split())
    if not re.search(r'[а-яё]', name, re.I) or len(slug(name)) < 2:
        return []
    return [{'provider': 'softbox', 'providerName': 'SoftBox', 'url': url, 'title': name[:300], 'aliases': [name[:300]],
             'kind': None, 'dubs': [], 'releaseDates': [], 'year': None} for url in pages().get(slug(name), [])[:4]]


def doramy_world_choices(text, base):
    """(dubs, seasons) of a Світ Дорам page: [{label, seasons: [{label, episodes: [Ashdi URLs]}]}]."""
    from player_catalog import choice, translation_kind
    from ua_players import is_playerjs
    if urlsplit(base).hostname != 'doramy.world':
        return [], []
    holder = BeautifulSoup(text, 'html.parser').select_one('[data-player]')
    try:
        players = json.loads(holder['data-player']) if holder else []
    except ValueError:
        return [], []
    dubs, numbers = [], set()
    for player in players if isinstance(players, list) else []:
        if not isinstance(player, dict):
            continue
        episodes = []
        for index, season in enumerate(player.get('seasons') or [], 1):
            if not isinstance(season, dict):
                continue
            stated = re.search(r'\d+', str(season.get('label') or ''))
            number = int(stated[0]) if stated else index
            for position, value in enumerate(season.get('episodes') or [], 1):
                try:
                    url = public_url(str(value or ''), resolve_dns=False)
                except SourceError:
                    continue  # An announced episode keeps its place without a player.
                if is_playerjs(url):
                    episodes.append({'number': position, 'season': number, 'url': url, 'title': 'Серия ' + str(position)})
        if not episodes:
            continue
        label = ' '.join(str(player.get('label') or '').split())
        kind = translation_kind(label)
        name = re.sub(r'\s*\((?:озвучення|субтитри|дубляж)\)\s*$', '', label, flags=re.I) or 'Украинская озвучка'
        numbers.update(item['season'] for item in episodes)
        dubs.append(choice(name, episodes[0]['url'], identity='doramyworld:' + base + ':' + label, kind=kind, language='uk',
                           player='Ashdi', episodes=episodes))
    return dubs, [{'number': number, 'name': 'Сезон ' + str(number), 'url': None} for number in sorted(numbers)]
