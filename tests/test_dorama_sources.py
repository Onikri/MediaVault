"""Dorama sources: Veoveo (Kinobox), Світ Дорам, SoftBox and the Ukrainian names of a card.

Markup, labels and JSON shapes are those read on 2026-12-25; signatures are removed."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'server'))
import dorama_sites
import kinobox_source
import media_download
import site_adapters
import source_discovery
import veoveo_source
from source_parser import PublicHttp, Resolver, SourceError

IFRAME = 'https://kurolesya.link/balancer-api/iframe?movie_id=110803&token=secret.token'
EMBED = 'https://kurolesya.link/balancer-api/iframe?movie_id=110803'
LIST = 'https://kurolesya.link/balancer-api/proxy/playlists/catalog-api/episodes?content-id=110803'
CDN = 'https://media.example/'


def master(*labels):
    lines = ['#EXTM3U']
    for height in (1080, 480):
        lines += [f'#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="audio{height}",NAME="{label}",DEFAULT={"NO" if index else "YES"},AUTOSELECT=YES,URI="a{height}-{index}.m3u8"'
                  for index, label in enumerate(labels)]
    for height in (1080, 480):
        lines += [f'#EXT-X-STREAM-INF:BANDWIDTH={height}000,RESOLUTION={height * 2}x{height},AUDIO="audio{height}"', f'v{height}.m3u8']
    return '\n'.join(lines) + '\n'


def entry(season, number, *files, title=None):
    return {'id': season * 100 + number, 'title': title, 'order': number, 'season': {'id': season, 'order': season},
            'episodeVariants': [{'title': name, 'filepath': CDN + path + '?pl=signature'} for name, path in files]}


class Http(PublicHttp):
    """Published documents by address without its query signature."""
    def __init__(self, documents):
        super().__init__()
        self.documents, self.asked = documents, []

    def document(self, value, *, headers=None, **_):
        self.asked.append(value)
        name = value.split('?pl=')[0]
        if name not in self.documents:
            raise SourceError('offline fixture')
        text = self.documents[name]
        return text if isinstance(text, str) else json.dumps(text), value, {}


SQUID = Http({
    LIST: [entry(3, 1, ('Оригинал', 's3e1.m3u8'), title='1 серия'), entry(1, 2, ('Оригинал', 's1e2.m3u8'), title='2 серия'),
           entry(1, 1, ('Оригинал', 's1e1.m3u8'), ('Default', 's1e1.mp4'), title='1 серия')],
    CDN + 's1e1.m3u8': master('01. Авторский. Ю. Сербин (RUS)', '02. Дубляж (RUS)', '03. Многоголосый. LostFilm (RUS)', '04. Многоголосый (RUS)',
                              '05. Многоголосый (RUS)', '07. Многоголосый. DniproFilm (UKR)', '08. Дубляж (UKR)', '12. Оригинал (KOR)', '13. Авторский. Ю. Сербин (RUS) AC3'),
    CDN + 's1e2.m3u8': master('01. Дубляж (RUS)', '02. Многоголосый. LostFilm (RUS)'),
    CDN + 's3e1.m3u8': master('01. Одноголосый. Ю. Сербин (RUS)', '02. Дубляж (RUS)', '08. Дубляж (UKR)'),
})


class VeoveoTests(unittest.TestCase):
    def test_audio_labels_become_dub_names_and_languages(self):
        read = lambda label: (lambda value: value and (value['name'], value['language']))(veoveo_source.track(label))
        self.assertEqual(read('03. Многоголосый. LostFilm (RUS)'), ('LostFilm', 'ru'))
        self.assertEqual(read('01. Авторский. Ю. Сербин (RUS)'), ('Ю. Сербин', 'ru'))
        self.assertEqual(read('07. Многоголосый. DniproFilm (UKR)'), ('DniproFilm', 'uk'))
        self.assertEqual(read('08. Дубляж (UKR)'), ('Украинский дубляж', 'uk'))
        self.assertEqual(read('02. Многоголосый (UKR)'), ('Украинский многоголосый', 'uk'))
        self.assertEqual(read('12. Оригинал (KOR)'), ('Оригинал (корейский)', 'ko'))
        self.assertEqual(read('Track 1 (RUS)'), ('Русская озвучка', 'ru'))
        self.assertIsNone(read('13. Авторский. Ю. Сербин (RUS) AC3'))

    def test_dubs_list_seasons_and_never_store_the_token(self):
        dubs, seasons = veoveo_source.choices(IFRAME, SQUID)
        voices = {dub['name']: dub for dub in dubs}
        self.assertEqual([item['number'] for item in seasons], [1, 3])
        self.assertEqual([(e['season'], e['number']) for e in voices['LostFilm']['episodes']], [(1, 1), (1, 2)])
        self.assertEqual([(e['season'], e['number']) for e in voices['Украинский дубляж']['episodes']], [(1, 1), (1, 2), (3, 1)])
        self.assertEqual((voices['DniproFilm']['language'], voices['DniproFilm']['player']), ('uk', 'Veoveo'))
        self.assertEqual(voices['Оригинал (корейский)']['kind'], 'original')
        self.assertNotIn('Default', voices)  # Nobody states what this file is voiced by.
        self.assertNotIn('token', json.dumps(dubs))
        self.assertNotIn('signature', json.dumps(dubs))

    def test_playback_finds_the_dub_by_label_whatever_its_number(self):
        voices = {dub['name']: dub for dub in veoveo_source.choices(IFRAME, SQUID)[0]}
        play = lambda name, index: Resolver(SQUID).resolve(voices[name]['episodes'][index]['url']).streams[0]
        self.assertEqual(play('LostFilm', 0)['audio'], 2)
        self.assertEqual(play('LostFilm', 1)['audio'], 1)
        self.assertEqual(play('Украинский дубляж', 2)['url'], CDN + 's3e1.m3u8?pl=signature')
        self.assertEqual(play('Украинский дубляж', 0)['headers']['Referer'], EMBED)
        with self.assertRaisesRegex(SourceError, 'нет выбранной озвучки'):
            play('DniproFilm', 1)

    def test_files_named_after_their_dub(self):
        http = Http({LIST: [entry(1, 1, ('Unicorn', 'one/parsed.json')), entry(1, 2, ('SoftBox Plus', 'two/parsed.json'), ('Track 5 AC3', 'x.m3u8'))],
                     CDN + 'one/parsed.json': {'sources': [{'label': '(Undetermined) 1', 'link': CDN + 'one/grouped.m3u8'}], 'subtitles': []},
                     CDN + 'x.m3u8': master('01. Дубляж (UKR)')})
        dubs, _ = veoveo_source.choices(IFRAME, http, names=[''])
        self.assertEqual({dub['name']: len(dub['episodes']) for dub in dubs}, {'Unicorn': 1, 'SoftBox Plus': 1, 'Украинский дубляж': 1})
        stream = veoveo_source.stream(next(d for d in dubs if d['name'] == 'Unicorn')['episodes'][0]['url'], http)
        self.assertEqual((stream['url'], stream['type'], stream.get('audio')), (CDN + 'one/grouped.m3u8', 'hls', None))

    def test_an_unnamed_file_needs_one_stated_dub(self):
        http = Http({LIST: [entry(1, 1, ('Default', 'a.mp4')), entry(1, 2, ('Default', 'b.mp4'))]})
        dubs, _ = veoveo_source.choices(IFRAME, http, names=['Русский. Дораманутая. AAC'])
        self.assertEqual([(dub['name'], dub['language'], len(dub['episodes'])) for dub in dubs], [('Дораманутая', 'ru', 2)])
        self.assertEqual(veoveo_source.stream(dubs[0]['episodes'][1]['url'], http)['url'], CDN + 'b.mp4?pl=signature')
        self.assertEqual([d['name'] for d in veoveo_source.choices(IFRAME, http, names=['Русский. Стандартная. AAC'])[0]], ['Русская озвучка'])
        self.assertEqual(veoveo_source.choices(IFRAME, http, names=['Русский. GreenTea. AAC', 'Корейский. AAC'])[0], [])
        self.assertEqual(veoveo_source.choices(IFRAME, http, names=[''])[0], [])

    def test_a_film_is_one_episode(self):
        http = Http({LIST: [entry(0, 0, ('Оригинал', 'film.m3u8'))], CDN + 'film.m3u8': master('01. Дубляж (RUS)')})
        dubs, seasons = veoveo_source.choices(IFRAME, http, film=True)
        self.assertEqual(seasons, [])
        self.assertEqual([(e['number'], e['season'], e['title']) for e in dubs[0]['episodes']], [(1, 1, 'Фильм')])
        self.assertEqual(veoveo_source.stream(dubs[0]['episodes'][0]['url'], http)['audio'], 0)

    def test_kinobox_offers_veoveo_before_alloha(self):
        row = {'type': 'Veoveo', 'iframeUrl': IFRAME, 'translations': [{'name': 'Русский. Дубляж. AAC'}]}
        found = kinobox_source.inspect_player(row, 'tv', SQUID)
        self.assertEqual((found['player'], found['url']), ('Veoveo', EMBED))
        self.assertIsNone(kinobox_source.inspect_player({**row, 'iframeUrl': 'https://kurolesya.link/other'}, 'tv', SQUID))

    def test_download_takes_the_chosen_dub(self):
        with tempfile.TemporaryDirectory() as folder:
            asked = []
            http = Http({CDN + 'm.m3u8': master('01. Дубляж (RUS)', '02. Дубляж (UKR)')})
            original = http.document

            def document(value, **options):
                asked.append(value.rsplit('/', 1)[-1])
                return original(value, **options) if value.endswith('m.m3u8') else ('#EXTM3U\n', value, {})
            http.document = document
            for audio, expected in ((1, 'a1080-1.m3u8'), (None, 'a1080-0.m3u8')):
                asked.clear()
                download = media_download.HlsDownload(http, folder, audio=audio)
                inner = download.materialize
                with patch.object(download, 'materialize', lambda url, name='video', depth=0: inner(url, name, depth) if not depth else (asked.append(url.rsplit('/', 1)[-1]) or [Path(name)])):
                    download.materialize(CDN + 'm.m3u8')
                self.assertIn(expected, asked)


SEARCH = '''<main class="main"><article id="post-1" class="post-1 dorama type-dorama"><div class="post-thumbnail">
<a href="https://doramy.world/dorama/sudylosia-buty-z-toboiu/"><span class="status-label">Завершено</span><img src="https://doramy.world/a.jpg" alt=""></a></div>
<div class="post-details"><h3 class="post-title"><a href="https://doramy.world/dorama/sudylosia-buty-z-toboiu/"><span>Судилося бути з тобою</span>
<span>Destined with You</span></a></h3><div class="date">20.12.2026</div></div></article>
<article class="post-2 post type-post"><h3 class="post-title"><a href="https://doramy.world/2026/10/15/novyna/">Новина про дораму</a></h3></article></main>'''
PLAYER = [{'label': 'Project U&A Lines (озвучення)', 'seasons': [{'label': None, 'episodes': ['https://ashdi.vip/vod/300385', '', 'https://ashdi.vip/vod/302892']}]},
          {'label': 'Команда (субтитри)', 'seasons': [{'label': 'Сезон 2', 'episodes': ['https://ashdi.vip/vod/5']}]}]
WORLD = '''<html><head><title>Судилося бути з тобою</title></head><body><h1>Судилося бути з тобою / Destined with You</h1>
<ul class="project-info-list"><li class="item"><span class="title">Оригінальна та інші назви: </span>
<span class="value">이 연애는 불가항력 / Irresistible Love / Поєднані долею</span></li>
<li class="item"><span class="title">Рік:</span><ul class="tax-list"><li><a href="https://doramy.world/date/2023/"> 2023 </a></li></ul></li></ul>
<button class="player-voice-btn" data-src="https://ashdi.vip/vod/300385">Project</button>
<div class="external-video-player-holder" data-player="%s"></div><iframe src="https://doramy.world/embed/"></iframe></body></html>''' % json.dumps(PLAYER).replace('"', '&quot;')
PAGE = 'https://doramy.world/dorama/sudylosia-buty-z-toboiu/'


class SiteTests(unittest.TestCase):
    def setUp(self):
        dorama_sites._pages.update(until=0.0, slugs={})

    def test_doramy_world_cards_carry_both_names_and_no_upload_year(self):
        cards = site_adapters.parse_search(site_adapters.BY_ID['doramyworld'], SEARCH, 'https://doramy.world/?s=x', 'x')
        self.assertEqual([(card['url'], card['aliases'], card['year']) for card in cards], [(PAGE, ['Судилося бути з тобою', 'Destined with You'], None)])

    def test_doramy_world_page_lists_dubs_seasons_and_the_release_year(self):
        http = Http({PAGE: WORLD})
        value = site_adapters.inspect_source(PAGE, http=http, kind='tv', state={})
        self.assertEqual((value['year'], value['complete'], http.asked), (2023, True, [PAGE]))
        self.assertIn('Поєднані долею', value['aliases'][0])
        dub, subtitles = value['dubs']
        self.assertEqual((dub['name'], dub['language'], dub['kind'], dub['player']), ('Project U&A Lines', 'uk', 'voice', 'Ashdi'))
        self.assertEqual([(e['season'], e['number'], e['url']) for e in dub['episodes']],
                         [(1, 1, 'https://ashdi.vip/vod/300385'), (1, 3, 'https://ashdi.vip/vod/302892')])
        self.assertEqual((subtitles['kind'], subtitles['episodes'][0]['season']), ('subtitles', 2))

    def test_softbox_addresses_follow_the_russian_name(self):
        for name, expected in (('Винченцо', 'vinchenco'), ('Отель «Дель Луна»', 'otel-del-luna'), ('Королева слёз', 'koroleva-slez'), ('Мышь', 'mysh'),
                               ('Алиса в Пограничье', 'alisa-v-pograniche'), ('Чёрный пёс', 'chernyj-pes'), ('Священная драгоценность', 'svjaschennaja-dragocennost'),
                               ('Персиковый источник Хэ Цзяцзя', 'persikovyj-istochnik-hje-czjaczja')):
            self.assertEqual(dorama_sites.slug(name), expected)

    def test_softbox_reads_its_sitemap_once(self):
        text = ''.join(f'<url><loc>https://softbox.club/{page}.html</loc></url>' for page in ('9235-delovoe-predlozhenie', '9147-delovoe-predlozhenie', '9070-mysh'))
        http = Http({dorama_sites.SITEMAP: text})
        with patch.object(dorama_sites, 'PublicHttp', lambda **_: http):
            rows = dorama_sites.search_softbox('Деловое предложение')
            self.assertEqual([row['url'] for row in rows], ['https://softbox.club/9235-delovoe-predlozhenie.html', 'https://softbox.club/9147-delovoe-predlozhenie.html'])
            self.assertTrue(all(row['year'] is None for row in rows))  # The page has to state it.
            self.assertEqual(dorama_sites.search_softbox('Business Proposal'), [])
            self.assertEqual(dorama_sites.search_softbox('Неизвестная дорама'), [])
        self.assertEqual(http.asked, [dorama_sites.SITEMAP])

    def test_softbox_down_is_an_unavailable_source_and_is_left_alone(self):
        http = Http({})
        with patch.object(dorama_sites, 'PublicHttp', lambda **_: http):
            answer = site_adapters.search_site(site_adapters.BY_ID['softbox'], 'Мышь', http=http)
            site_adapters.search_site(site_adapters.BY_ID['softbox'], 'Мышь', http=http)
        self.assertEqual((answer['status'], len(http.asked)), ('unavailable', 1))

    def test_softbox_page_states_year_names_and_russian_voices(self):
        page, player = 'https://softbox.club/9367-vinchenco.html', 'https://kodikplayer.com/serial/1/abc/720p'
        http = Http({page: f'<h1> Винченцо </h1><div class="sb-story__orig">Vincenzo / Binsenjo</div><dl class="sb-facts"><div><dt>Год</dt><dd><a href="https://softbox.club/xfsearch/year/2021/">2021</a></dd></div></dl><iframe src="{player}"></iframe>',
                     player: '<div class="serial-translations-box"><select><option data-media-id="1" data-media-hash="a1" data-title="SoftBox" value="1">SoftBox</option>'
                             '<option data-media-id="2" data-media-hash="a2" data-title="Оригинал" value="2">Оригинал</option></select></div>'})
        value = site_adapters.inspect_source(page, http=http, kind='tv', state={})
        self.assertEqual((value['title'], value['year'], value['aliases']), ('Винченцо', 2021, ['Vincenzo / Binsenjo']))
        self.assertEqual({dub['name']: dub['language'] for dub in value['dubs']}, {'SoftBox': 'ru', 'Оригинал': 'und'})


class Answer:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return {'results': {'bindings': [{'item': {'value': item}, 'name': {'value': name, 'xml:lang': language}} for item, language, name in self.rows]}}


class NameTests(unittest.TestCase):
    CARD = {'title': 'Милый дом', 'aliases': ['Милый дом'], 'kind': 'tv', 'year': 2020, 'ids': {'kinopoisk': '1331277'}}

    def setUp(self):
        source_discovery._names.clear()

    def test_a_card_gets_its_ukrainian_and_english_names(self):
        rows = [('Q1', 'uk', 'Милий дім (серіал)'), ('Q1', 'en', 'Sweet Home'), ('Q1', 'uk', 'Любий дім')]
        with patch('requests.get', return_value=Answer(rows)) as get:
            card = source_discovery.search_card(self.CARD)
            source_discovery.search_card(self.CARD)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(card['titles'], {'uk': 'Милий дім', 'en': 'Sweet Home'})
        self.assertEqual(card['aliases'], ['Милый дом', 'Милий дім', 'Любий дім', 'Sweet Home'])
        self.assertEqual((card['title'], card['ids'], card['year']), ('Милый дом', self.CARD['ids'], 2020))

    def test_two_records_or_no_answer_add_nothing(self):
        import requests
        with patch('requests.get', return_value=Answer([('Q1', 'uk', 'Перша'), ('Q2', 'uk', 'Друга')])):
            self.assertEqual(source_discovery.search_card(self.CARD)['aliases'], ['Милый дом'])
        source_discovery._names.clear()
        with patch('requests.get', side_effect=requests.ConnectionError):
            self.assertEqual(source_discovery.search_card(self.CARD)['aliases'], ['Милый дом'])

    def test_complete_cards_and_anime_do_not_ask(self):
        with patch('requests.get') as get:
            source_discovery.search_card({**self.CARD, 'titles': {'uk': 'Милий дім', 'en': 'Sweet Home'}})
            source_discovery.search_card({**self.CARD, 'ids': {}})
            source_discovery.search_card({**self.CARD, 'kind': 'anime'})
        get.assert_not_called()

    def test_dorama_sites_serve_films_and_series_only(self):
        for kind, expected in (('tv', True), ('movie', True), ('anime', False)):
            ids = {site.id for site in source_discovery.discovery_sites(kind)}
            self.assertEqual({'doramyworld', 'softbox'} <= ids, expected)


if __name__ == '__main__':
    unittest.main()
