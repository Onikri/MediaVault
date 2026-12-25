"""Rinko Comics catalogue, public WordPress chapter pagination and reader."""

import base64
import json
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup

from manga_madara import SEGMENT, image_url, node_text, release_date
from manga_series_port import Cards, Meta, SeriesPort, picture
from manga_webcomics import param, query_url
from source_parser import SourceAccessError, SourceError

ROOT = 'https://rinkocomics.com'
AJAX = ROOT + '/wp-admin/admin-ajax.php'
TITLE = rf'/comic/({SEGMENT})/?'
READER = rf'/(?:comic/)?({SEGMENT}(?:/{SEGMENT}){{0,2}})/?'
NONCE = re.compile(r'comicworld_ajax\s*=\s*\{[^}]*"nonce"\s*:\s*"([a-zA-Z0-9_-]{6,64})"')


def public_form(url, data, referer):
    parts = urlsplit(referer)
    return (url == AJAX and parts.netloc == 'rinkocomics.com' and re.fullmatch(TITLE, parts.path)
            and set(data) == {'action', 'nonce', 'comic_id', 'offset', 'order', 'ui'}
            and (data['action'], data['order'], data['ui']) == ('load_more_chapters', 'desc', 'v2')
            and re.fullmatch(r'[a-zA-Z0-9_-]{6,64}', str(data['nonce']))
            and re.fullmatch(r'[1-9]\d{0,11}', str(data['comic_id']))
            and re.fullmatch(r'\d{1,5}', str(data['offset'])))


def page_list(payload):
    """Image addresses of an open chapter: base64 of a 16-byte mask followed by the masked JSON list."""
    try:
        raw = base64.b64decode(payload, validate=True)
        values = json.loads(bytes(byte ^ raw[i % 16] for i, byte in enumerate(raw[16:])))
    except (ValueError, IndexError):
        raise SourceError('Rinko Comics не предоставил список страниц.') from None
    if not isinstance(values, list):
        raise SourceError('Rinko Comics не предоставил список страниц.')
    return values


class Rinko(SeriesPort):
    cards = Cards('#cwBrowse ul > li > a[href]', '', ':scope > span:nth-of-type(2)', 'img', next='nav[aria-label=Pages] a.next')
    meta = Meta('main h1', 'meta[property="og:image"]', '#cwSynopsis', '', 'main a[href*="/comics_genres/"]',
                '', 'main dt:-soup-contains("Author") + dd', 'main dt:-soup-contains("Status") + dd')

    def __init__(self):
        super().__init__(('4915548839286527736', 'Rinko Comics', 'en', ROOT, True), TITLE, READER, interval=.35)

    def is_chapter(self, url):
        path = urlsplit(url).path.rstrip('/')
        return (super().is_chapter(url) and not self.is_title(url) and
                bool(re.search(r'(?:^|[/_-])(?:chapter|ch|episode|ep|chap)[-_/\d]', path, re.I)
                     or ('/' in path.strip('/') and re.match(r'^\d+(?:[.-]\d+)?$', path.rsplit('/', 1)[1]))))

    def title_for(self, url):
        value = param(url, 'mv_rinko_title')
        if re.fullmatch(SEGMENT, value):
            return ROOT + f'/comic/{value}/'
        match = re.match(rf'/comic/({SEGMENT})/', urlsplit(url).path)
        return ROOT + '/comic/' + match[1] + '/' if match else ''

    def saved_chapter_matches(self, target, title):
        return bool(self.is_chapter(target) and (
            self.title_key(self.title_for(target)) == self.title_key(title) or self.confirm_archive_membership(target, title)))

    def catalogue(self, http, page=1, *, query='', sort='popular', tag=''):
        query = self.catalogue_params(page, query, tag)
        target = ROOT + ('/comic/' if page == 1 else f'/comic/page/{page}/')
        params = {'sort': 'latest' if sort == 'updated' else 'popular'}
        if query:
            params['q'] = query
        if tag and re.fullmatch(SEGMENT, tag):
            params['genres[]'] = tag
        return self.card_rows(*self.document(http, query_url(target, **params)), self.cards)

    def metadata(self, doc, url, spec):
        row = super().metadata(doc, url, spec)
        cover = doc.select_one(spec.cover)
        row['cover'] = picture(cover, url, ('content',)) or row.get('cover', '')
        return row

    def vocabulary(self, http):
        doc, _ = self.document(http, ROOT + '/comic/')
        result = []
        for node in doc.select('#cwBrowse input[name="genres[]"]'):
            key = node.get('value', '')
            label = node_text(node.find_next_sibling())
            if label and re.fullmatch(SEGMENT, key):
                result.append({'key': key, 'label': label, 'kind': 'genre'})
        return result

    def chapter_rows(self, doc, final, title):
        for node in doc.select('a.chapter-item'):
            href = node.get('href', '')
            target = self.site_link(node.get('data-permalink') or href, final)
            if not target or not self.is_chapter(target):
                continue
            labels = node.select(':scope > span > span')
            label = node_text(labels[0]) if labels else node.get('data-title', '')
            locked = bool('data-reason' in node.attrs or 'locked-chapter' in node.get('class', ())
                          or href in ('', '#') or node.select_one('.chapter_price'))
            target = query_url(target, mv_rinko_title=self.title_key(title), mv_rinko_locked=int(locked))
            stamp = node_text(labels[1]).split(' · ')[0] if len(labels) > 1 else ''
            chapter = self.chapter(target, label, date=release_date(stamp, '%b %d, %Y'))
            if locked:
                chapter.update(available=False, title='🔒 ' + chapter['title'])
            yield chapter

    def chapters(self, http, doc, final):
        rows = {c['url']: c for c in self.chapter_rows(doc, final, final)}
        button = doc.select_one('#cwMoreChapters[data-comic-id]')
        nonce = NONCE.search(str(doc)) if button else None
        offset = min(int(button['data-offset']), len(rows)) if button and button.get('data-offset', '').isdigit() else len(rows)
        if not nonce:
            return self.order(rows), bool(button)
        for _ in range(100):
            form = {'action': 'load_more_chapters', 'nonce': nonce[1], 'comic_id': button['data-comic-id'], 'offset': str(offset),
                    'order': 'desc', 'ui': 'v2'}
            raw, url, _ = http.document(AJAX, method='POST', data=form, headers={'Referer': final}, action='native-series-form')
            if url != AJAX:
                raise SourceError('Rinko Comics перенаправил запрос глав.')
            payload = json.loads(raw)
            if payload.get('success') is not True:
                return self.order(rows), True
            fragment = (payload.get('data') or {}).get('html') or ''
            batch = list(self.chapter_rows(BeautifulSoup(fragment, 'html.parser'), final, final))
            if not batch:
                return self.order(rows), False
            rows.update((c['url'], c) for c in batch)
            offset += len(batch)
        return self.order(rows), True

    def pages(self, http, url):
        if param(url, 'mv_rinko_locked') == '1' or urlsplit(url).fragment == 'lock':
            raise SourceAccessError('Глава доступна на условиях Rinko Comics.')
        doc, final = self.page_document(http, url.split('?', 1)[0])
        return [image_url(value, final) for value in page_list(node_text(doc.select_one('script#cwPages')))]


SOURCES = (Rinko(),)
