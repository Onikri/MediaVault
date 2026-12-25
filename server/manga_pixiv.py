"""Pixiv manga series through the site's own guest JSON.

Only series are listed: they have a chapter list. Guests get all-ages works only."""

import re

from manga_direct_payloads import JsonSeries
from manga_series_port import MAX_CHAPTERS
from manga_webcomics import param, query_url
from source_parser import SourceAccessError, SourceError


HOST = 'www.pixiv.net'


class Pixiv(JsonSeries):
    def __init__(self, identity):
        super().__init__(identity, r'/(user/[0-9]{1,12}/series/[0-9]{1,12})/?', r'/(artworks/[0-9]{1,12})/?',
                         interval=.5)

    def title_key(self, url):
        match = self.TITLE_PATH.fullmatch(self.path(url))
        return match[1] if match else ''

    def chapter_key(self, url):
        owner = param(url, 'series').partition('-')
        return f'user/{owner[0]}/series/{owner[2]}' if owner[2] else ''

    def title_for(self, url):
        return f'{self.ROOT}/{self.chapter_key(url)}'

    def saved_chapter_matches(self, target, title):
        return self.is_chapter(target)

    def page_headers(self, url):
        return {'Referer': self.ROOT + '/'}

    @staticmethod
    def path(url):
        return re.sub(r'^https?://[^/]+', '', url).split('?')[0].split('#')[0]

    def body(self, http, path, **params):
        value = self.json(http, query_url(self.ROOT + path, lang=self.LANGUAGE.split('-')[0], **params))
        if not isinstance(value, dict) or value.get('error') or not isinstance(value.get('body'), (dict, list)):
            raise SourceAccessError('Pixiv не предоставил эти данные гостю.')
        return value['body']

    def illusts(self, http, page, query):
        if query:
            body = self.body(http, '/touch/ajax/search/illusts', word=query, s_mode='s_tc', type='manga',
                             mode='safe', p=page)
        else:
            body = self.body(http, '/touch/ajax/latest', type='manga', p=page)
        rows = body.get('illusts') if isinstance(body, dict) else None
        if not isinstance(rows, list):
            raise SourceError('Pixiv изменил формат списка.')
        return rows

    def catalogue(self, http, page=1, *, query='', sort='popular', tag=''):
        if type(page) is not int or not 1 <= page <= 500 or not isinstance(query, str):
            raise SourceError('Некорректные параметры каталога Pixiv.')
        query, rows, seen = query.strip()[:160], {}, 0
        # Most fresh works belong to no series, so one catalogue page spans several site pages.
        for number in range((page - 1) * 4 + 1, page * 4 + 1):
            illusts = self.illusts(http, number, query)
            seen = len(illusts)
            for illust in illusts:
                series = illust.get('series') if isinstance(illust, dict) else None
                if not isinstance(series, dict) or illust.get('x_restrict') not in (None, 0, '0'):
                    continue
                owner = series.get('userId') or series.get('user_id') or (illust.get('author_details') or {}).get('user_id')
                url = self.canonical(f'{self.ROOT}/user/{owner}/series/{series.get("id")}')
                title = str(series.get('title') or '')
                if url and title and self.is_title(url):
                    cover = series.get('coverImage')
                    row = self.record(url, title, cover if isinstance(cover, str) else illust.get('url') or '')
                    rows.setdefault(row['id'], row)
            if not seen or len(rows) >= 40:
                break
        return list(rows.values()), bool(seen) and page < 500

    def series(self, http, url):
        owner, key = self.title_key(url).split('/')[1::2]
        data = self.body(http, f'/touch/ajax/illust/series/{key}').get('series')
        if not isinstance(data, dict) or not data.get('title'):
            raise SourceError('Pixiv не предоставил карточку серии.')
        found, last = [], 0
        while len(found) < MAX_CHAPTERS:
            part = self.body(http, f'/touch/ajax/illust/series_content/{key}',
                             last_order=last).get('series_contents')
            if not isinstance(part, list) or not part:
                break
            found += [row for row in part if isinstance(row, dict) and str(row.get('id', '')).isdigit()]
            last += len(part)
        first = found[0] if found else {}
        cover = data.get('coverImage')
        row = self.record(url, data['title'], cover if isinstance(cover, str) else first.get('url') or '',
                          description=str(data.get('caption') or ''),
                          authors=[str((first.get('author_details') or {}).get('user_name') or '')],
                          tags=[tag for tag in first.get('tags') or [] if isinstance(tag, str)])
        chapters = [self.chapter(f'{self.ROOT}/artworks/{item["id"]}?series={owner}-{key}',
                                 str(item.get('title') or ''), n=len(found) - index)
                    for index, item in enumerate(found)]
        return row, sorted(chapters, key=lambda item: item['number'])

    def pages(self, http, url):
        artwork = self.path(url).rsplit('/artworks/', 1)[-1].strip('/')
        body = self.body(http, f'/ajax/illust/{artwork}/pages')
        if not isinstance(body, list):
            raise SourceError('Pixiv изменил формат страниц.')
        return [str(((item.get('urls') or {}).get('original')) or '') for item in body if isinstance(item, dict)]


def public_api(host, path, query):
    if host != HOST:
        return False
    return bool(re.fullmatch(r'/touch/ajax/(?:search/illusts|latest|illust/series(?:_content)?/[0-9]{1,12})'
                             r'|/ajax/illust/[0-9]{1,12}/pages', path))


SOURCES = tuple(Pixiv((sid, 'Pixiv', language, 'https://' + HOST, False)) for sid, language in (
    ('2134233417037741790', 'ja'), ('4964829535501435742', 'en'), ('5123765142540943901', 'ko'),
    ('6934645150441404855', 'zh'), ('7732030561788182970', 'zh-tw')))
