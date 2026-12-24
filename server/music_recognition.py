"""«Что за песня?»: a short clip goes to Shazam through ShazamIO (MIT).

The browser sends ten seconds of 16 kHz mono sound, never the whole file. Only
the acoustic fingerprint computed here leaves for Shazam; the clip is not
stored. Shazam limits how often one address may ask, so requests are spaced out
and a refusal is reported with the time to wait, not retried behind its back."""
import array, asyncio, io, math, re, sys, time, wave
from urllib.parse import urlsplit
from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool

RATE = 16000
SHORTEST, LONGEST = 3, 13
SPACING = 2.5
COOLDOWN = 60
QUIET = 40
next_request = 0.0
blocked_until = 0.0


def clip(data):
    """Check the uploaded sound and return its samples' loudness."""
    try:
        with wave.open(io.BytesIO(data)) as sound:
            shape = sound.getnchannels(), sound.getsampwidth(), sound.getframerate(), sound.getcomptype()
            length = sound.getnframes() / RATE
            samples = array.array('h', sound.readframes(sound.getnframes()))
    except (wave.Error, EOFError, ValueError):
        raise HTTPException(422, 'Не удалось прочитать запись. Попробуй ещё раз.') from None
    if shape != (1, 2, RATE, 'NONE') or not samples:
        raise HTTPException(422, 'Нужна запись WAV: 16 кГц, один канал.')
    if not SHORTEST <= length <= LONGEST:
        raise HTTPException(422, 'Нужен отрывок от 3 до 13 секунд.')
    if sys.byteorder == 'big':
        samples.byteswap()
    # Every eighth sample is plenty to tell silence from music.
    part = samples[::8]
    return math.sqrt(sum(value * value for value in part) / len(part))


def picture(value):
    parts = urlsplit(str(value or ''))
    return parts.geturl() if parts.scheme == 'https' and (parts.hostname or '').endswith('.mzstatic.com') else ''


def song(answer):
    """The fields the player needs, or None when Shazam found nothing."""
    track = answer.get('track') if isinstance(answer, dict) else None
    if not isinstance(track, dict) or not track.get('title'):
        return None
    facts = {}
    for section in track.get('sections') or []:
        if isinstance(section, dict) and section.get('type') == 'SONG':
            for row in section.get('metadata') or []:
                facts[str(row.get('title', '')).casefold()] = str(row.get('text', ''))[:200]
    images = track.get('images') if isinstance(track.get('images'), dict) else {}
    link = str(track.get('url') or '')
    return {
        'id': re.sub(r'\D', '', str(track.get('key') or ''))[:20],
        'title': str(track['title'])[:250],
        'artist': str(track.get('subtitle') or '')[:300],
        'album': facts.get('アルバム') or facts.get('album') or '',
        'year': facts.get('リリース') or facts.get('released') or '',
        'genre': str((track.get('genres') or {}).get('primary') or '')[:60],
        'cover': picture(images.get('coverarthq') or images.get('coverart')),
        'shazamUrl': link if link.startswith('https://www.shazam.com/') else '',
    }


def best(results):
    """The record to play at once. Shazam may answer with a translated title
    («The Brave» for «勇者»), so the artist's own unaltered upload also counts."""
    match = next((r for r in results if r.get('match')), None) or next((r for r in results if r.get('score', 0) >= .3), None)
    return match['id'] if match else ''


async def ask_shazam(data):
    from aiohttp_retry import ExponentialRetry
    from shazamio import HTTPClient, Shazam
    # The Japanese edition keeps every title in its own script: «勇者», not «The
    # Brave», and «Группа крови». YouTube then finds the original recording.
    async with HTTPClient(retry_options=ExponentialRetry(attempts=1)) as client:
        return await Shazam(language='ja-JP', endpoint_country='JP', http_client=client).recognize(data)


def limited(seconds):
    seconds = max(1, math.ceil(seconds))
    return HTTPException(429, f'Shazam просит подождать {seconds} с. Потом повтори запись.', headers={'Retry-After': str(seconds)})


async def identify(data):
    global next_request, blocked_until
    now = time.monotonic()
    if blocked_until > now:
        raise limited(blocked_until - now)
    start = max(now, next_request)
    if start - now > 8:
        raise limited(start - now)
    next_request = start + SPACING
    await asyncio.sleep(start - now)
    try:
        return await asyncio.wait_for(ask_shazam(data), 15)
    except Exception as error:
        if type(error).__name__ == 'RateLimited':
            blocked_until = time.monotonic() + COOLDOWN
            raise limited(COOLDOWN) from None
        raise HTTPException(502, 'Shazam сейчас не отвечает. Повтори запись позже.') from None


def install(app, viewer):
    @app.post('/music/recognize')
    async def recognize(request: Request, subject=Depends(viewer)):
        data = await request.body()
        if await run_in_threadpool(clip, data) < QUIET:
            raise HTTPException(422, 'Музыку почти не слышно. Поднеси устройство ближе или прибавь звук.')
        found = song(await identify(data))
        if not found:
            return {'found': False, 'recordings': [], 'best': ''}
        from music_playback import recordings
        try:
            search = await run_in_threadpool(recordings, found['title'], found['artist'])
        except Exception:
            search = {'results': []}
        return {'found': True, 'song': found, 'recordings': search['results'], 'best': best(search['results'])}
