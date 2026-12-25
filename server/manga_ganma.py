"""GANMA! through the persisted queries of its own web client.

Only chapters the website reads for a guest are open; app-only and coin chapters stay marked."""

import json
import re
from urllib.parse import urlsplit, urlunsplit

from manga_direct_payloads import JsonSeries
from manga_ninth_routes import Route, register
from source_parser import SourceAccessError, SourceError


ROOT = 'https://ganma.jp'
API = ROOT + '/api/graphql'
QUERIES = {
    'home': 'b65659a4a5689bac97168591122219b69ee089d840b0415ace241d0caebee900',
    'magazineDetail': '9a1460a42f8d04c70b23bb9ad763d0dbef2eb6f5d05dafca98ca2be8a2bfe867',
    'storyInfoList': 'acd460c52a231029d09e1ccca0aa06b99ae8163d5edff661cd64984ebb6dc4c3',
    'magazineStoryForReader': '44e35d8af09515a315b06090723b72753828cf799466e3e1d722786844676617',
    'magazinesByKeywordSearch': '55c7ca6cce30d8abdb0b32d00ad678ba37c03dd9b4851daf5ab5df5d41ce3ccc',
}


def body(operation, variables):
    return json.dumps({'operationName': operation, 'variables': variables, 'extensions': {
        'persistedQuery': {'version': 1, 'sha256Hash': QUERIES[operation]}}}, separators=(',', ':')).encode()


def route(url, method, data, headers):
    if url.netloc != 'ganma.jp' or url.path != '/api/graphql' or url.query or method != 'POST':
        return None
    try:
        value = json.loads(data)
        if data != body(value['operationName'], value['variables']):
            return None
    except (KeyError, TypeError, ValueError):
        return None
    return Route(headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'Origin': ROOT,
                          'Referer': ROOT + '/web', 'X-From': ROOT + '/web'}, post=True, data=data, redirect=False)


register('ganma', route)


class Ganma(JsonSeries):
    def __init__(self):
        super().__init__(('8045942616403978870', 'GANMA!', 'ja', ROOT, False),
                         r'/web/magazine/([A-Za-z0-9_.-]{1,80})/?',
                         r'/web/reader/([A-Za-z0-9_.-]{1,80}/[A-Za-z0-9-]{1,64})/0/?', interval=.4)

    def chapter_key(self, url):
        match = self.CHAPTER_PATH.fullmatch(urlsplit(url).path)
        return match[1].split('/')[0] if match else ''

    def title_for(self, url):
        return f'{ROOT}/web/magazine/{self.chapter_key(url)}'

    def chapter_identity(self, url):
        return urlsplit(url).path.rstrip('/')

    def page_headers(self, url):
        return {'Referer': ROOT + '/'}

    def call(self, http, operation, variables):
        self.origin.wait(getattr(http, 'deadline', None))
        raw, _, _ = http.document(API, method='POST', data=body(operation, variables), action='n9:ganma')
        try:
            data = json.loads(raw)['data']
        except (KeyError, TypeError, ValueError):
            raise SourceError('GANMA! изменил формат API.') from None
        if not isinstance(data, dict):
            raise SourceError('GANMA! изменил формат API.')
        return data

    def row_of(self, item):
        url = self.canonical(f'{ROOT}/web/magazine/{item.get("alias")}')
        title = str(item.get('title') or '')
        if not url or not title or not self.is_title(url):
            return None
        cover = item.get('todaysJacketImageURL') or item.get('rectangleWithLogoImageURL') or ''
        return self.record(url, title, cover)

    def catalogue(self, http, page=1, *, query='', sort='popular', tag=''):
        if type(page) is not int or not 1 <= page <= 50 or not isinstance(query, str):
            raise SourceError('Некорректные параметры каталога GANMA!.')
        query = query.strip()[:80]
        if page > 1 or tag:
            return [], False
        # The site has one ranking; there is no other order to ask for.
        if query:
            data = self.call(http, 'magazinesByKeywordSearch', {'keyword': query, 'after': None})
            items = [edge.get('node') for edge in (data.get('searchComic') or {}).get('edges') or []]
        else:
            items = (self.call(http, 'home', {}).get('ranking') or {}).get('totalRanking') or []
        rows = (self.row_of(item) for item in items if isinstance(item, dict))
        return [row for row in rows if row], False

    def series(self, http, url):
        alias = self.title_key(url)
        data = self.call(http, 'magazineDetail', {'magazineIdOrAlias': alias}).get('magazine')
        if not isinstance(data, dict) or not data.get('title'):
            raise SourceError('GANMA! не предоставил карточку тайтла.')
        row = self.record(url, data['title'],
                          data.get('squareWithLogoImageURL') or data.get('rectangleWithLogoImageURL') or '',
                          description=str(data.get('description') or ''),
                          authors=[str(data.get('authorName') or '')],
                          genres=[str(tag.get('name')) for tag in data.get('magazineTags') or [] if isinstance(tag, dict)])
        listed = self.call(http, 'storyInfoList', {'magazineIdOrAlias': alias, 'first': 9999, 'after': None})
        edges = (((listed.get('magazine') or {}).get('storyInfos') or {}).get('edges')) or []
        chapters = []
        for index, edge in enumerate(edges):
            node = (edge or {}).get('node') or {}
            story = self.canonical(f'{ROOT}/web/reader/{alias}/{node.get("storyId")}/0')
            if not story or not self.is_chapter(story):
                continue
            condition = node.get('contentsAccessCondition') or {}
            free = (condition.get('__typename') == 'FreeStoryContentsAccessCondition'
                    and not (condition.get('info') or {}).get('coins')) or node.get('isPurchased') is True
            web = (node.get('storyContents') or {}).get('__typename') == 'StoryContents'
            label = ' '.join(filter(None, (node.get('title'), node.get('subtitle'))))
            chapter = self.chapter(story, label, n=len(edges) - index)
            if not (free and web):
                chapter.update(locked=True, available=False)
            chapters.append(chapter)
        return row, sorted(chapters, key=lambda item: item['number'])

    def pages(self, http, url):
        alias, story = urlsplit(url).path.strip('/').split('/')[2:4]
        data = self.call(http, 'magazineStoryForReader', {'magazineIdOrAlias': alias, 'storyId': story})
        contents = (data.get('magazine') or {}).get('storyContents') or {}
        images = contents.get('pageImages')
        if contents.get('error') or not isinstance(images, dict):
            raise SourceAccessError('GANMA! открывает эту главу только после входа или в приложении.')
        base, sign = str(images.get('pageImageBaseURL') or ''), str(images.get('pageImageSign') or '')
        count = images.get('pageCount')
        if type(count) is not int or not base.startswith('https://') or not re.fullmatch(r'[\w%&=.~-]{1,2000}', sign):
            raise SourceError('GANMA! изменил формат страниц.')
        return [urlunsplit(urlsplit(f'{base}{number}.jpg')._replace(query=sign)) for number in range(1, count + 1)]


SOURCES = (Ganma(),)
