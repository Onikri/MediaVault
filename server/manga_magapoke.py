"""Magazine Pocket (keiyoushi ``src/ja/magazinepocket``).

The same Kodansha web API as K Manga with its own header names, no birthday cookie
and its own tile charsets. Only episodes without a point price open."""

import hashlib
import json
import re
from urllib.parse import parse_qsl, urlencode, urlsplit

from manga_direct_payloads import JsonSeries
from manga_japanese_readers import packed_refs
from manga_kmanga import HASH, KMangaPage, form, hashed, tile_order
from manga_ninth_routes import Route, register
from manga_webcomics import query_url
from source_parser import SourceAccessError, SourceError


ROOT = 'https://pocket.shonenmagazine.com'
API = 'https://api.pocket.shonenmagazine.com'
ID = r'[0-9]{1,10}'
CHARSETS = ('svdk0m7acl', 'q6jtf2xnog')
PATHS = {
    '/ranking/all': {'ranking_id', 'offset', 'limit'}, '/title/list': {'title_id_list'},
    '/web/search/title': {'keyword', 'limit'}, '/genre/list': {'genre_id_list'},
    '/web/episode/viewer': {'episode_id'}, '/episode/list': {'episode_id_list'},
}


def request_hash(params):
    joined = ','.join(hashed(key, params[key]) for key in sorted(params))
    return hashlib.sha512((hashlib.sha256(joined.encode()).hexdigest() + hashed('', '')).encode()).hexdigest()


def route(url, method, data, headers):
    if url.netloc != 'api.pocket.shonenmagazine.com' or url.path not in PATHS:
        return None
    signature = headers.get('X-Manga-Hash', '')
    if method == 'POST':
        args = form(data) if url.path == '/episode/list' and not url.query else None
    else:
        try:
            rows = parse_qsl(url.query, keep_blank_values=True, max_num_fields=4)
        except ValueError:
            return None
        args = dict(rows) if data is None and len(rows) == len(dict(rows)) and url.path != '/episode/list' else None
    if args is None or set(args) != PATHS[url.path] or not HASH.fullmatch(signature) or request_hash(args) != signature:
        return None
    if any(key.endswith('_id_list') and not re.fullmatch(rf'{ID}(?:,{ID}){{0,4999}}', value)
           for key, value in args.items()):
        return None
    sent = {'Accept': 'application/json', 'X-Manga-Platform': '3', 'X-Manga-Is-Crawler': 'false',
            'X-Manga-Hash': signature, 'X-Manga-Client-Id': '0', 'Origin': ROOT, 'Referer': ROOT + '/'}
    if method == 'POST':
        sent['Content-Type'] = 'application/x-www-form-urlencoded'
        return Route(headers=sent, post=True, data=urlencode(args).encode(), redirect=False)
    return Route(headers=sent, redirect=False)


register('magapoke', route)


class MagazinePocket(JsonSeries):
    def __init__(self):
        super().__init__(('583369548372015159', 'Magazine Pocket', 'ja', ROOT, False), rf'/title/({ID})',
                         rf'/title/({ID})/episode/({ID})', interval=.3)

    def title_for(self, url):
        return f'{ROOT}/title/{self.chapter_key(url)}'

    def chapter_identity(self, url):
        match = self.CHAPTER_PATH.fullmatch(urlsplit(url).path)
        return match.groups() if match else ()

    def call(self, http, path, post=False, **args):
        headers = {'X-Manga-Hash': request_hash(args)}
        self.origin.wait(getattr(http, 'deadline', None))
        if post:
            raw, _, _ = http.document(API + path, method='POST', data=urlencode(args).encode(), headers=headers,
                                      action='n9:magapoke')
        else:
            raw, _, _ = http.document(query_url(API + path, **args), headers=headers, action='n9:magapoke')
        try:
            data = json.loads(raw)
        except ValueError:
            raise SourceError('Magazine Pocket изменил формат API.') from None
        if not isinstance(data, dict) or data.get('status') != 'success':
            raise SourceError('Magazine Pocket отклонил запрос API.')
        return data

    def title_row(self, item, **extra):
        if not isinstance(item, dict) or type(item.get('title_id')) is not int or not isinstance(item.get('title_name'), str):
            return None
        cover = item.get('thumbnail_image_url') or item.get('banner_image_url') or item.get('thumbnail_rect_image_url') or ''
        return self.record(f'{ROOT}/title/{item["title_id"]:05d}', item['title_name'].strip(), cover, **extra)

    def catalogue(self, http, page=1, *, query='', sort='popular', tag=''):
        query = self.catalogue_params(page, query, tag)
        if query:
            if page > 1:
                return [], False
            data = self.call(http, '/web/search/title', keyword=query, limit='99999')
            listed = data.get('search_title_list') or data.get('title_list') or []
            return [row for item in listed if (row := self.title_row(item))], False
        data = self.call(http, '/ranking/all', ranking_id='30', offset=str((page - 1) * 25), limit='26')
        found = data.get('ranking_title_list') or data.get('title_list') or []
        ids = [f'{item.get("id", item.get("title_id")):05d}' for item in found if isinstance(item, dict)
               and type(item.get('id', item.get('title_id'))) is int]
        if not ids:
            return [], False
        listed = self.call(http, '/title/list', title_id_list=','.join(ids[:25]))
        return [row for item in listed.get('title_list') or [] if (row := self.title_row(item))], len(ids) > 25

    def series(self, http, url):
        key = self.title_key(url)
        listed = self.call(http, '/title/list', title_id_list=key).get('title_list') or []
        detail = next((item for item in listed if isinstance(item, dict) and item.get('title_id') == int(key)), None)
        if detail is None or not isinstance(detail.get('episode_id_list'), list):
            raise SourceError('Magazine Pocket не предоставил карточку тайтла.')
        row = self.title_row(detail, description=str(detail.get('introduction_text') or '').strip(),
                             authors=[str(detail.get('author_text') or '')])
        episodes = [str(value) for value in detail['episode_id_list'] if type(value) is int]
        chapters = {}
        for start in range(0, min(len(episodes), 2000), 50):
            data = self.call(http, '/episode/list', post=True, episode_id_list=','.join(episodes[start:start + 50]))
            for item in data.get('episode_list') or []:
                if not isinstance(item, dict) or type(item.get('episode_id')) is not int:
                    continue
                target = f'{ROOT}/title/{key}/episode/{item["episode_id"]}'
                n = item.get('index') if type(item.get('index')) is int else None
                name = ' '.join(str(item.get('episode_name') or '').split()) or ('Episode' if n is None else f'Episode {n}')
                locked = ((item.get('point') or 0) > 0 and item.get('badge') != 3
                          and item.get('rental_finish_time') is None)
                chapters[target] = {**self.chapter(target, name, float(n) if n is not None else None,
                                                   str(item.get('start_time') or '')[:10]),
                                    'season': 1, 'locked': locked}
        return row, self.order(chapters)

    def pages(self, http, url):
        title, episode = self.chapter_identity(url)
        try:
            data = self.call(http, '/web/episode/viewer', episode_id=episode)
        except SourceError as error:
            if 'HTTP 400' in str(error):
                raise SourceAccessError('Эпизод Magazine Pocket доступен только после покупки или аренды.') from None
            raise
        seed = data.get('scramble_seed')
        if not isinstance(seed, str) or data.get('episode_id') != int(episode):
            raise SourceError('Magazine Pocket вернул другой эпизод.')
        order = tile_order(seed, int(title), int(episode), CHARSETS)
        rows = []
        for link in data.get('page_list') or []:
            target = urlsplit(link if isinstance(link, str) else '')
            if target.scheme != 'https' or target.netloc != 'mgpk-cdn.magazinepocket.com':
                raise SourceError('Magazine Pocket изменил адрес страниц.')
            rows.append(KMangaPage(link, order=order))
        return packed_refs(rows, url)


SOURCES = (MagazinePocket(),)
