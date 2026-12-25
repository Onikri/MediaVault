import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'server'))

import manga_ganma
import manga_magapoke
import manga_pixiv


class StorePortTests(unittest.TestCase):
    def test_ganma_route_allows_only_its_own_persisted_queries(self):
        url = urlsplit(manga_ganma.API)
        body = manga_ganma.body('magazineDetail', {'magazineIdOrAlias': 'demo'})
        self.assertTrue(manga_ganma.route(url, 'POST', body, {}).post)
        self.assertIsNone(manga_ganma.route(url, 'POST', body.replace(b'magazineDetail', b'home'), {}))
        self.assertIsNone(manga_ganma.route(url, 'GET', None, {}))

    def test_ganma_marks_coin_and_app_only_chapters(self):
        adapter = manga_ganma.SOURCES[0]

        def node(story, condition, kind):
            return {'node': {'storyId': story, 'title': story, 'contentsAccessCondition': condition,
                             'storyContents': {'__typename': kind}}}

        free = {'__typename': 'FreeStoryContentsAccessCondition'}
        replies = {
            'magazineDetail': {'magazine': {'title': 'Demo'}},
            'storyInfoList': {'magazine': {'storyInfos': {'edges': [
                node('a1', free, 'StoryContents'),
                node('a2', {'__typename': 'PurchaseStoryContentsAccessCondition'}, 'StoryContents'),
                node('a3', free, 'AppStoryContents')]}}},
        }
        with patch.object(adapter, 'call', lambda http, operation, variables: replies[operation]):
            _, chapters = adapter.series(None, adapter.ROOT + '/web/magazine/demo')
        self.assertEqual(sorted(row.get('locked', False) for row in chapters), [False, True, True])

    def test_magazine_pocket_route_checks_the_signature(self):
        args = {'episode_id': '309458'}
        url = urlsplit(manga_magapoke.API + '/web/episode/viewer?episode_id=309458')
        signed = {'X-Manga-Hash': manga_magapoke.request_hash(args)}
        self.assertIsNotNone(manga_magapoke.route(url, 'GET', None, signed))
        self.assertIsNone(manga_magapoke.route(url, 'GET', None, {'X-Manga-Hash': '0' * 128}))
        crowded = urlsplit(manga_magapoke.API + '/ranking/all?a=1&b=2&c=3&d=4&e=5')
        self.assertIsNone(manga_magapoke.route(crowded, 'GET', None, signed))

    def test_pixiv_lists_series_only_and_reads_original_pages(self):
        adapter = manga_pixiv.SOURCES[0]
        illusts = [{'series': {'id': '7', 'userId': '3', 'title': 'Series'}, 'x_restrict': '0'},
                   {'series': None}, {'series': {'id': '8', 'userId': '3', 'title': 'Adult'}, 'x_restrict': '1'}]

        def body(http, path, **params):
            if path.endswith('/pages'):
                return [{'urls': {'original': 'https://i.pximg.net/a.jpg'}}]
            return {'illusts': illusts if params.get('p') == 1 else []}

        with patch.object(adapter, 'body', body):
            rows, _ = adapter.catalogue(None)
            pages = adapter.pages(None, adapter.ROOT + '/artworks/5?series=3-7')
        self.assertEqual([row['title'] for row in rows], ['Series'])
        self.assertEqual(pages, ['https://i.pximg.net/a.jpg'])
        self.assertTrue(manga_pixiv.public_api('www.pixiv.net', '/ajax/illust/5/pages', ''))
        self.assertFalse(manga_pixiv.public_api('www.pixiv.net', '/ajax/user/1', ''))


if __name__ == '__main__':
    unittest.main()
