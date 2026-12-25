"""Audit direct source profiles without changing source or index health."""

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from threading import Lock
import time
from traceback import extract_tb
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]


def emit(row):
    print(json.dumps(row, ensure_ascii=True), flush=True)


def candidates():
    import manga_native_registry
    import manga_native_sources as native

    return dict(manga_native_registry.profiles()), native.ADAPTERS


def probe_archive():
    payload = BytesIO()
    server = ROOT / 'server'
    paths = [Path(__file__), *sorted(server.glob('*.py')), server / 'manga_native_activation.json',
             server / 'manga_source_transport.json']
    with ZipFile(payload, 'w', ZIP_DEFLATED) as archive:
        for path in paths:
            archive.write(path, path.relative_to(ROOT).as_posix())
    return payload.getvalue()


# A title may have no hosted chapters, sell its first one or carry a name the
# site's own search cannot find. Such a result says nothing about the source,
# so the probe opens a few more titles before it reports the failure.
SAMPLES = 4
CHAPTERS = 3
SAMPLE_BUDGET = 70
SAMPLE_FAILURES = frozenset({'empty', 'paid_only', 'search_mismatch', 'source_error', 'restricted', 'identity_mismatch'})
STEPS = ('catalogue', 'search', 'chapters', 'pages')


def audit(adapter, check_search, check_chapters, check_pages=False):
    from source_parser import PublicHttp
    # Requests run in the source's transport scope, so its declared routes
    # (Japan exit, browser-challenge solver) apply exactly as in the reader.
    from source_transport import solver_budget

    extra = solver_budget(adapter.SOURCE_ID, 0)  # a browser-challenge solve, when declared
    http = PublicHttp(timeout=(3, 6), deadline=time.monotonic() + 12 + extra, source=adapter.SOURCE_ID,
                      operation='catalogue')
    result = {'phase': 'catalogue'}
    try:
        rows = guarded(result, lambda: read_catalogue(adapter, http, result))
        if rows is None:
            return result
        usable = [row for row in rows if 2 <= len(row['title']) <= 100] or rows
        picks = list(dict.fromkeys([0, len(usable) // 2, 1, len(usable) - 1]))[:SAMPLES]
        best, trail, end = None, [], time.monotonic() + SAMPLE_BUDGET + extra
        samples = [usable[i] for i in picks if i < len(usable)]
        for tried, sample in enumerate(samples, 1):
            if tried == 3 and (best['status'] == 'restricted' or (best['status'], best['phase']) == ('empty', 'chapters')):
                # Licensed hits are often the only closed or emptied titles of a site.
                samples[2:] = recent_titles(adapter, http, extra) or samples[2:]
                sample = samples[2]
            attempt = {**result, 'samples': tried}
            guarded(attempt, lambda: read_title(adapter, http, sample, attempt, extra,
                                                check_search, check_chapters, check_pages))
            trail.append([sample['url'], attempt['phase'], attempt['status'], attempt.get('detail', '')[:80]])
            if best is None or progress(attempt) > progress(best):
                best = attempt
            if (attempt['status'] not in SAMPLE_FAILURES or attempt.get('reason') in {'challenge', 'region_blocked'}
                    or time.monotonic() > end):
                break
        return best if best['status'] == 'passed' or len(trail) == 1 else {**best, 'trail': trail}
    finally:
        http.close()


def recent_titles(adapter, http, extra):
    http.operation, http.deadline = 'catalogue', time.monotonic() + 12 + extra
    found = {}
    guarded(found, lambda: found.update(rows=adapter.catalogue(http, sort='updated')[0]))
    rows = found.get('rows') or []
    return [rows[i] for i in dict.fromkeys((len(rows) // 3, len(rows) - 1)) if 0 <= i < len(rows)]


def progress(result):
    return result['status'] == 'passed', *(bool(result.get(step)) for step in reversed(STEPS))


def guarded(result, read):
    from source_parser import SourceAccessError, SourceError, SourceRateLimitError, SourceTemporaryError

    try:
        return read()
    except SourceRateLimitError as error:
        result.update(status='rate_limited', retry_after_seconds=error.retry_after)
    except SourceAccessError as error:
        result.update(status='restricted', **reason(error))
    except SourceTemporaryError as error:
        result.update(status='temporary_error', **reason(error))
    except SourceError as error:
        status = re.search(r'HTTP (\d{3})', str(error))
        result.update(status='source_error', http=int(status[1]) if status else None, **reason(error))
    except Exception as error:
        result.update(status='adapter_error', error_type=type(error).__name__, where=raised_at(error), **reason(error))
    return None


def read_catalogue(adapter, http, result):
    # Walk the listing the indexer walks: a language profile's popular page may
    # show titles that have no chapters in its language.
    options = {'sort': adapter.index_sort} if getattr(type(adapter), 'index_sort', None) else {}
    rows, more = adapter.catalogue(http, **options)
    result.update(rows=len(rows), more=bool(more))
    if not rows:
        result['status'] = 'empty'
        return None
    for row in rows:
        target = adapter.site_link(row.get('url'))
        if (str(row.get('sourceId')) != adapter.SOURCE_ID or not row.get('title') or not target
                or not matches_route(adapter, target, 'title')):
            result['status'] = 'identity_mismatch'
            return None
    result['catalogue'] = True
    return rows


def read_title(adapter, http, sample, result, extra, check_search, check_chapters, check_pages):
    result['sample'] = sample['url']
    if check_search:
        result['phase'] = http.operation = 'search'
        http.deadline = time.monotonic() + 12 + extra
        from manga_native_sources import search_rows

        result['search'] = bool(search_rows(adapter, http, sample['title'], lambda row: row.get('id') == sample['id']))
    if check_chapters:
        result['phase'] = http.operation = 'chapters'
        http.deadline = time.monotonic() + 12 + extra
        detail = adapter.inspect(sample['url'], http)
        episodes = detail.get('episodes', [])
        result.update(chapter_count=len(episodes), chapters_truncated=bool(detail.get('truncated')))
        if detail.get('pages') or str(detail.get('sourceId')) != adapter.SOURCE_ID or detail.get('id') != sample['id']:
            result['status'] = 'identity_mismatch'
            return
        if not episodes:
            result['status'] = 'empty'
            return
        for entry in episodes:
            url = adapter.site_link(entry.get('url'))
            if not url or not matches_route(adapter, url, 'chapter'):
                result['status'] = 'identity_mismatch'
                return
        result['chapters'] = True
        result['locked_chapters'] = sum(1 for entry in episodes if entry.get('locked'))
        if check_pages:
            result['phase'] = 'pages'
            # Paid chapters stay listed; the reader check uses the open ones.
            opened = [entry for entry in episodes if not entry.get('locked')]
            if not opened:
                result['status'] = 'paid_only'
                return
            choices = [opened[i] for i in dict.fromkeys((0, len(opened) - 1, len(opened) // 2))][:CHAPTERS]
            for last, entry in ((entry is choices[-1], entry) for entry in choices):
                attempt = {}
                guarded(attempt, lambda: read_pages(adapter, http, entry, attempt, extra))
                if attempt.get('pages') or last or attempt['status'] not in SAMPLE_FAILURES | {'not_image'}:
                    break
            result.update(attempt)
            if not attempt.get('pages'):
                return
    if check_search and not result['search']:
        result.update(status='search_mismatch', phase='search')
        return
    result['status'] = 'passed'


def read_pages(adapter, http, entry, result, extra):
    http.operation = 'pages'
    http.deadline = time.monotonic() + 20 + extra
    chapter = adapter.inspect(entry['url'], http)
    http.operation = 'images'
    pages = chapter.get('pages') or []
    result['page_count'] = len(pages)
    if not pages:
        result['status'] = 'empty'
        return
    # Fetch the first image exactly as the reader and CBZ export do.
    from manga_download import image_extension
    from manga_page_media import fetch_page, page_reference
    from suwayomi_bridge import page_image, parse_reference

    first = pages[0]
    target = chapter.get('url') or entry['url']
    custom = getattr(adapter, 'page_headers', None)
    headers = custom(target) if custom else {'Referer': target}
    if parse_reference(first):
        raw = page_image(first)[0]
    elif reference := page_reference(first):
        raw = fetch_page(http, reference, headers)[0]
    else:
        response, _ = http._open(first, headers=headers)
        try:
            raw = bytearray()
            for block in response.iter_content(65536):
                raw.extend(block)
                if len(raw) > 30 * 1024 * 1024:
                    break
        finally:
            response.close()
    if not image_extension(bytes(raw[:32])):
        result['status'] = 'not_image'
        return
    result.update(image_bytes=len(raw), pages=True)


def reason(error):
    """The transport's machine status and a short message: what exactly to fix or record."""
    from source_parser import source_status

    return {'reason': source_status(error), 'detail': ' '.join(str(error).split())[:200]}


def raised_at(error):
    frames = [frame for frame in extract_tb(error.__traceback__) if Path(frame.filename).parent.name == 'server']
    return f'{Path(frames[-1].filename).name}:{frames[-1].lineno}' if frames else None


def matches_route(adapter, url, kind):
    matcher = getattr(adapter, 'is_' + kind, None)
    if matcher is not None:
        return matcher(url)
    return bool(getattr(adapter, kind.upper() + '_PATH').fullmatch(urlsplit(url).path))


def probe_suwayomi(source, check_search, check_chapters, check_pages):
    from manga_solver import source_timeout
    from source_parser import SourceError
    from suwayomi_bridge import BridgeError, Client

    sid = str(source['id'])
    timeout = source_timeout(sid, 8)
    result, phase = {}, 'catalogue'
    client = Client()
    try:
        data = client.get(f'/source/{sid}/popular/1', timeout=timeout)
        rows = data.get('mangaList', [])
        result.update(rows=len(rows), more=bool(data.get('hasNextPage')))
        sample = next((row for row in rows if type(row.get('id')) is int and 2 <= len(row.get('title') or '') <= 100), None)
        if not sample:
            return {**result, 'status': 'empty', 'phase': phase}
        result['catalogue'] = True
        if check_search:
            phase = 'search'
            found = client.get(f'/source/{sid}/search', {'searchTerm': sample['title'], 'pageNum': 1}, timeout=timeout)
            result['search'] = any(row.get('id') == sample['id'] for row in found.get('mangaList', []))
        if check_chapters:
            phase = 'chapters'
            mid = sample['id']
            detail = client.get(f'/manga/{mid}', {'onlineFetch': 'true'}, timeout=timeout)
            detail_source = str(detail.get('sourceId') or (detail.get('source') or {}).get('id') or '')
            if detail_source and detail_source != sid:
                return {**result, 'status': 'identity_mismatch', 'phase': phase}
            chapters = client.get(f'/manga/{mid}/chapters', {'onlineFetch': 'true'}, timeout=timeout)
            result['chapter_count'] = len(chapters)
            chapter = next((row for row in reversed(chapters) if type(row.get('index')) is int and row['index'] >= 1), None)
            if chapter is None:
                return {**result, 'status': 'empty', 'phase': phase}
            result['chapters'] = True
            if check_pages:
                phase = 'pages'
                index = chapter['index']
                count = client.get(f'/manga/{mid}/chapter/{index}', timeout=max(timeout, 10)).get('pageCount')
                if type(count) is not int or count < 1:
                    return {**result, 'status': 'empty', 'phase': phase}
                raw, _ = client.get(f'/manga/{mid}/chapter/{index}/page/0', {'updateProgress': 'false'},
                                    timeout=max(timeout, 10), image=True)
                result.update(pages=True, page_count=count, image_bytes=len(raw))
        if check_search and not result['search']:
            return {**result, 'status': 'search_mismatch', 'phase': 'search'}
        return {**result, 'status': 'passed', 'phase': phase}
    except BridgeError as error:
        return {**result, 'status': error.code, 'phase': phase}
    except SourceError:
        return {**result, 'status': 'source_error', 'phase': phase}
    except (AttributeError, KeyError, TypeError, ValueError):
        return {**result, 'status': 'format', 'phase': phase}
    finally:
        client.close()


def ignore_browser_checks():
    """Drop declared challenge-solver and browser-fingerprint settings for this run.

    A profile that passes this way needs nothing but its ordinary exit; one
    that fails names the browser check as the reason it stays off."""
    from dataclasses import replace
    import source_transport

    parse_rule = source_transport.parse_rule

    def plain(value):
        rule = parse_rule(value)
        return rule if rule.exit == 'warp' else replace(rule, solver=False, tls='')

    source_transport.parse_rule = plain


def probe_origin(adapters, enabled, check_search, check_chapters, check_pages=False, *, suwayomi=False):
    rate_limited = False
    for adapter in adapters:
        started = time.monotonic()
        sid, name = (str(adapter['id']), adapter['name']) if suwayomi else (adapter.SOURCE_ID, adapter.NAME)
        probe = probe_suwayomi if suwayomi else audit
        result = {'status': 'deferred', 'phase': 'catalogue'} if rate_limited else probe(adapter, check_search, check_chapters, check_pages)
        rate_limited |= result['status'] in {'rate_limited', 'rate-limit'}
        yield {'source_id': sid, 'name': name, 'enabled': sid in enabled,
               'route': 'suwayomi' if suwayomi else 'direct', 'ms': round((time.monotonic()-started)*1000), **result}


def live(args):
    sys.path.insert(0, str(ROOT / 'server'))
    if args.plain:
        ignore_browser_checks()
    profiles, enabled = candidates()
    if args.suwayomi:
        from suwayomi_bridge import sources

        profiles = {str(row['id']): row for row in sources()}
    unknown = set(args.source) - profiles.keys()
    if unknown:
        raise SystemExit('No profile for this route: ' + ', '.join(sorted(unknown)))

    def identity(row):
        return (str(row['id']), row['name']) if args.suwayomi else (row.SOURCE_ID, row.NAME)

    def order(row):
        sid, name = identity(row)
        return sid in enabled, name.casefold(), sid

    ordered = sorted(profiles.values(), key=order)
    if args.inactive:
        ordered = [row for row in ordered if identity(row)[0] not in enabled]
    if args.source:
        selected = [row for row in ordered if identity(row)[0] in args.source]
    else:
        selected = ordered[args.offset:args.offset + args.batch_size]
    groups = defaultdict(list)
    for adapter in selected:
        base = adapter.get('baseUrl', '') if args.suwayomi else adapter.ROOT
        groups[urlsplit(base).hostname].append(adapter)
    started = time.monotonic()
    emit({'event': 'started', 'total_profiles': len(profiles), 'selected': len(selected), 'origins': len(groups),
          'route': 'suwayomi' if args.suwayomi else 'direct', 'workers': args.workers,
          'search': args.search, 'chapters': args.chapters, 'inactive_only': args.inactive})
    statuses = Counter()
    operations = Counter()
    lock = Lock()

    def run(group):
        # Written as each profile finishes: a run cut off by PROBE_TIMEOUT
        # keeps the results of a host whose other profiles were still pending.
        for result in probe_origin(group, enabled, args.search, args.chapters, args.pages, suwayomi=args.suwayomi):
            with lock:
                statuses[result['status']] += 1
                operations.update(key for key in ('catalogue', 'search', 'chapters', 'pages') if result.get(key))
                emit({'event': 'source', **result})

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(run, group) for group in groups.values()]):
            future.result()
    emit({'event': 'summary', 'completed': sum(statuses.values()), 'catalogues_returned': operations['catalogue'],
          'searches_matched': operations['search'], 'chapter_lists_returned': operations['chapters'],
          'images_returned': operations['pages'],
          'statuses': dict(statuses), 'seconds': round(time.monotonic() - started, 2)})


def over_ssh(host, args):
    payload = probe_archive()
    bootstrap = """
import io, runpy, sys, tempfile, zipfile
from pathlib import Path
with tempfile.TemporaryDirectory() as folder:
    zipfile.ZipFile(io.BytesIO(sys.stdin.buffer.read())).extractall(folder)
    script = Path(folder) / 'scripts/probe-native-source-batch.py'
    sys.argv = [str(script)] + ARGS
    runpy.run_path(str(script), run_name='__main__')
"""
    # A hard limit inside the container, so a source that ignores its
    # deadline cannot keep the probe (or the importer's CPU) busy.
    limit = max(30, int(os.environ.get('PROBE_TIMEOUT') or 3600))
    runner = ['docker', 'exec', '-i', 'oracle-importer-1', 'timeout', '-s', 'KILL', str(limit), 'python', '-B', '-c',
              'ARGS=' + repr(args) + '\n' + bootstrap]
    command = ('from pathlib import Path\nimport subprocess\n'
               'if Path("/opt/mediavault/deploy.lock").exists(): raise SystemExit("Deployment active")\n'
               'raise SystemExit(subprocess.run(' + repr(runner) + ', input=' + repr(payload) + ').returncode)')
    return subprocess.run(['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=6', host, 'sudo -n python3 -'],
                          input=command.encode()).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch-size', type=int, default=150, choices=range(1, 201), metavar='1-200')
    parser.add_argument('--offset', type=int, default=0)
    parser.add_argument('--inactive', action='store_true', help='Limit the window to unactivated direct profiles.')
    parser.add_argument('--suwayomi', action='store_true', help='Probe the installed extension directly through Suwayomi.')
    parser.add_argument('--workers', type=int, default=8, choices=range(1, 13), metavar='1-12')
    parser.add_argument('--source', action='append', default=[], help='Repeat to rerun particular source IDs.')
    parser.add_argument('--search', action='store_true', help='Also look up one returned title by exact ID.')
    parser.add_argument('--chapters', action='store_true', help='Validate one title’s chapter list without downloading images.')
    parser.add_argument('--pages', action='store_true', help='Also open the first chapter and fetch its first image.')
    parser.add_argument('--plain', action='store_true',
                        help='Ignore declared browser-check solving, to see which profiles work without it.')
    parser.add_argument('--ssh', metavar='HOST', help='Run temporarily inside the importer through SSH.')
    args = parser.parse_args()
    if args.offset < 0 or len(args.source) > args.batch_size or args.source and (args.offset or args.inactive):
        parser.error('Supply a nonnegative offset with an optional inactive filter, or up to batch-size explicit IDs.')
    if args.ssh:
        if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.@-]*', args.ssh):
            parser.error('Invalid SSH host or alias.')
        remote_args = ['--batch-size', str(args.batch_size), '--offset', str(args.offset), '--workers', str(args.workers)]
        remote_args += [value for source in args.source for value in ('--source', source)]
        if args.inactive:
            remote_args.append('--inactive')
        if args.suwayomi:
            remote_args.append('--suwayomi')
        if args.search:
            remote_args.append('--search')
        if args.chapters:
            remote_args.append('--chapters')
        if args.pages:
            remote_args.append('--pages')
        if args.plain:
            remote_args.append('--plain')
        return over_ssh(args.ssh, remote_args)
    live(args)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
