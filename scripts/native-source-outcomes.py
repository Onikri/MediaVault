"""Write docs/native-source-outcomes.csv: what each source variant does now and why.

    python scripts/native-source-outcomes.py probe.jsonl...

A variant is direct when the server has an active adapter. Otherwise the reason is, in
order: a decision not to carry the source, a recorded site-level finding, the newest
probe result, or the absence of an adapter."""

import collections
import csv
import importlib.util
import json
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'server'))
spec = importlib.util.spec_from_file_location('apply_native_probe', ROOT / 'scripts' / 'apply-native-probe.py')
applied = importlib.util.module_from_spec(spec)
spec.loader.exec_module(applied)

# Site-level findings of 2026-12-25, keyed by the inventory source name.
FINDINGS = {}


def note(kind, reason, names):
    for name in names.split('; '):
        FINDINGS[name] = (kind, reason)


note('browser_check', 'Сайт отдаёт страницы только после проверки браузера или капчи',
     'ManhuaUS; Manhwa-raw; ManhwaRead; Manhwalike; Manga-Bay; MangaBuff; MeiToon; MiuRaw; Photos18; Raven Scans; '
     'ToonHey; Wildtoon; XAsiat; XoManga; Zinmanga.net; Digital Comic Museum; Ero18x; Toonkotsu; Goda; '
     'Comick (Unoriginal); Com-X; BatCave; Kagane; LikeManga; Manhuarm; OniSaga; The Blank; Comix; MangaFire; '
     'MangaCloud; Temple Scan; Newtoki (SBXH); DeviantArt; Coffee Manga (Unoriginal); YakshaComics; ReiManga; '
     'Alphapolis; FireCross; Alpha Manga; EbookRenta; BookWalker Japan; Manga Ball')
note('refused', 'Сайт отклоняет запросы сервера (403 или регион)',
     'Docomo; Comic Grast; Honto; VyvyManga; VIZ; Frieren; Megatokyo; One Punch Man Online; Kiutaku; '
     'Manhwa Comics; Battle in 5 Seconds; Pixivコミック')
note('login', 'Страницы доступны только после входа или покупки',
     'MintManga; DMM; FANZA; Rose Squad Scans; Madokami; DreComi+; Manga-5; MangaBang; MangaBox; MangaPlaza; V2PH; '
     'がうがうモンスター＋; Webnex; BookWalker; Manga Million; Goraku Web; ManhwaZ')
note('own_server', 'Нужен адрес сервиса самого пользователя',
     'Komga; Komga (2); Komga (3); LANraragi (1); LANraragi (2); Mango; StashApp; Bakkin Self-hosted')
note('site_gone', 'Домен не существует или сайт не отвечает',
     'New Manhwa; MangaHe; AHottie; Anisa Scans; YaoiHot; Zinmanga; Gone with the Blastwave; Hades Scans; '
     'LustToon; TodayManga; Lily Manga; Manhua Zonghe; Manhwa68; KaliScan.org (unoriginal); Aunt Manhwa; '
     'ComicK Fanmade; ManhwaManhua; GingeRTooN; ManhwaZone; ScansGG; Grim Scans; WitchScans; WuxiaWorld; Luminare; '
     'Monochrome Custom; SMBC; TopManhua.net; Kyokotsu; NovelCool; Niadd; Rizz Comic; Manga Trend; Dark Science; '
     'CyComi')
note('extension_only', 'Расширение требует исполнять в нём код сайта или токен браузера',
     'Mangago; Comikey; Comikey Brasil; Mangamo; HDoujin; SchaleNetwork; Yabai; Doujin.io - J18; MangaNo')
note('browser_check', 'Изображения открываются только после проверки браузера', 'MangaDot')
note('empty', 'У этого языка на сайте нет тайтлов с главами', 'MangaDex; NamiComi')
note('moved', 'Сайт переехал на новый движок или адрес, нужен новый адаптер', 'INKRUSH; Manhwa Toon; NihonKuni')
note('site_gone', 'Домен не существует или раздел удалён', 'Luminare Translations; 늑대닷컴 - 포토툰; '
     'Read Black Clover Manga Online; Read The Beginning After The End Manga Online; Saturday Morning Breakfast Comics')
note('refused', 'Сайт отклоняет запросы сервера (403 или регион)',
     'Battle In 5 Seconds After Meeting; Frieren Online; VIZ Shonen Jump; VIZ Manga')

# Adapters not written yet: protected viewers, rotating DRM or an app-only API.
UNWRITTEN = 'Прямой адаптер не написан: у сайта защищённая читалка или собственный закрытый API'
HELD = 'Отключён раньше решением проекта (список HOLD_NAMES)'
NOT_CARRIED = ('Не переносится: архив рисованной порнографии или платных постов; в списках таких архивов '
               'встречались сексуализированные изображения несовершеннолетних')
PROBE = {
    'rate_limited': 'Сайт ограничивает частоту запросов сервера',
    'temporary_error': 'Сайт не ответил, ответил ошибкой или не уложился в бюджет времени',
    'search_mismatch': 'Поиск сайта не находит тайтл из его же каталога',
    'deferred': 'Отложено: сайт уже ограничил соседние варианты',
}


def outcome(row, live, results):
    sid, name = row['source_id'], row['source']
    if sid in live:
        return 'direct', 'Работает напрямую'
    if name in applied.HOLD_NAMES:
        return 'held', HELD
    if (row['package'].removeprefix(applied.PACKAGE_PREFIX) in applied.NOT_CARRIED
            or name in {'Coomer', 'Kemono', 'Pawchive'}):
        return 'not_carried', NOT_CARRIED
    if name in FINDINGS:
        return FINDINGS[name]
    result = results.get(sid)
    if result and result.get('status') in PROBE:
        return result['status'], PROBE[result['status']]
    if result and result.get('status') != 'passed':
        detail = ' '.join(str(result.get('detail') or result.get('reason') or result.get('status')).split())
        return 'probe_failed', f'Проба не прошла на шаге {result.get("phase")}: {detail[:160]}'
    if row['adapter']:
        return 'unverified', 'Адаптер есть, полной проверки на сервере ещё не было'
    return 'no_adapter', UNWRITTEN


def main():
    import manga_native_sources

    results = {}
    for path in sys.argv[1:]:
        for line in Path(path).read_text(encoding='utf-8').splitlines():
            row = json.loads(line)
            if row.get('event') == 'source':
                results[row['source_id']] = row
    with (ROOT / 'docs/native-source-inventory.csv').open(newline='', encoding='utf-8') as file:
        rows = list(csv.DictReader(file))
    counts = collections.Counter()
    with (ROOT / 'docs/native-source-outcomes.csv').open('w', newline='', encoding='utf-8') as file:
        writer = csv.writer(file, lineterminator='\n')
        writer.writerow(['source_id', 'source', 'language', 'outcome', 'reason'])
        for row in rows:
            kind, reason = outcome(row, manga_native_sources.ADAPTERS, results)
            counts[kind] += 1
            writer.writerow([row['source_id'], row['source'], row['language'], kind, reason])
    print(len(rows), dict(counts.most_common()))


if __name__ == '__main__':
    main()
