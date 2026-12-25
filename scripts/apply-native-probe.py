"""Record live probe results in the migration register and the activation list.

Reads JSON lines written by ``probe-native-source-batch.py --search --chapters
--pages`` (later files override earlier ones for the same ID). A profile is
activated only when catalogue, exact search, chapter list, page list and the
first image (fetched the way the reader and CBZ export fetch it) all passed.
"""

import argparse
import csv
import json
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / 'docs/native-source-inventory.csv'
ACTIVATION = ROOT / 'server/manga_native_activation.json'
LIVE = ('search', 'catalogue', 'metadata', 'chapters', 'pages')
# Sources whose current route carries more than the direct adapter does:
# manga_discovery searches them with the owner's Lib session or their own
# dedicated search modules. MangaDex profiles activate normally: an activated
# profile still falls back to the Russian alias resolution in its search.
# YaoiChan was removed by the owner (manga_source_coverage.REMOVED_DOMAINS).
HOLD_NAMES = frozenset({'MangaLib', 'HentaiLib', 'SlashLib', 'Senkognito', 'HentaiChan', 'HenChan',
                        'HentaiChan.cc', 'Hitomi', 'HManga', 'ReManga', 'Remanga', 'YaoiChan'})

# Archives of drawn pornography whose listings mix in sexualised minors. Their
# profiles are never switched on, whatever a probe returns.
NOT_CARRIED = frozenset('''
    all.akuma all.allporncomicsco all.comicsvalley all.danbooru all.doujiva all.fsicomics all.hdoujin
    all.hentai3 all.hentaienvy all.hentaiera all.hentaifox all.hentaihand all.hentailoop all.hentairox
    all.hentaizap all.imhentai all.koharu all.luscious all.mitaku all.myreadingmanga all.nhentaicom
    all.nhentaito all.nhentaixxx all.simplyhentai all.yabai en.cartoonporn en.doujinio en.doujins
    en.eggporncomics en.eighteenporncomic en.fourporncomic en.hentai3zcc en.hentaifc en.hentaihere en.hentaikun
    en.hentaipill en.hentaisco en.ilikecomix en.milftoon en.myhentaicomics en.oppaistream en.porncomix
    en.pornhwadbreader en.spyfakku en.xlecx en.xyzcomics ja.momonga ja.raw18 ru.allhentai ru.henchan ru.hentailib
    ru.nudemoon
'''.split())
PACKAGE_PREFIX = 'eu.kanade.tachiyomi.extension.'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('results', nargs='+', type=Path)
    parser.add_argument('--evidence', default='native-source-verification.md#активация-прямых-источников')
    args = parser.parse_args()
    final = {}
    for path in args.results:
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get('event') == 'source' and row.get('route', 'direct') == 'direct':
                final[row['source_id']] = row
    passed = {sid for sid, row in final.items()
              if row.get('status') == 'passed' and row.get('search') and row.get('chapters') and row.get('pages')}
    with REGISTER.open(newline='', encoding='utf-8') as file:
        reader = csv.DictReader(file)
        fields, rows = reader.fieldnames, list(reader)
    for row in rows:
        if row['source_id'] in passed:
            for key in LIVE:
                row[key] = 'verified'
            if row['evidence'] in {'', 'pending'}:
                row['evidence'] = args.evidence
    with REGISTER.open('w', newline='', encoding='utf-8') as file:
        writer = csv.DictWriter(file, fieldnames=fields, lineterminator='\n')
        writer.writeheader()
        writer.writerows(rows)
    known = {row['source_id'] for row in rows if row['source'] not in HOLD_NAMES}
    carried = {row['source_id'] for row in rows
               if row['package'].removeprefix(PACKAGE_PREFIX) not in NOT_CARRIED}
    try:
        current = set(json.loads(ACTIVATION.read_text(encoding='utf-8'))['sourceIds'])
    except (OSError, ValueError, KeyError):
        current = set()
    # NOT_CARRIED stops new activations only: sources that already run directly stay on.
    listed = sorted((current | passed & carried) & known)
    ACTIVATION.write_text(json.dumps({'checkedAt': date.today().isoformat(), 'sourceIds': listed}, indent=0) + '\n',
                          encoding='utf-8')
    print(json.dumps({'probed': len(final), 'passed': len(passed), 'activated': len(listed)}))


if __name__ == '__main__':
    main()
