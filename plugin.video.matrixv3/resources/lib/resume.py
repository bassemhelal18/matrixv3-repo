# -*- coding: utf-8 -*-
"""resume.py - كمّل مشاهدة: مكان التوقف + علامة اتشاف (محلي، من غير حساب).
Local "Continue watching": while a video plays we save its position every ~10 s
in resume.json (profile folder). Next play of the same title starts there; at 90%
it is marked watched. We store the PAGE link (not the stream: stream links expire).
"""
import json
import os
import re
import sys
import threading

from resources.lib import kodi, params

MIN_SECONDS = 60      # أقل من كده ماينفعش نكمّل منه
WATCHED_RATIO = 0.9   # من 90% يتعلّم اتشاف
SAVE_EVERY = 2        # كل 2 دورة × 5 ثواني = 10 ثواني
MAX_ENTRIES = 60


def enabled():
    return kodi.setting('resume.enabled', 'true') != 'false'


def _file():
    return os.path.join(kodi.profile_path(), 'resume.json')


def _load():
    try:
        with open(_file(), encoding='utf-8') as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return {}
    # المفاتيح بتتحسب من محتوى كل مدخل (يغطي النسخ القديمة)
    return {key_of(e.get('mt'), e.get('site'), e.get('name'), e.get('season'), e.get('episode')): e
            for e in raw.values() if isinstance(e, dict)}


def _write(data):
    if len(data) > MAX_ENTRIES:  # الأحدث بس
        newest = sorted(data.items(), key=lambda kv: kv[1].get('ts', 0), reverse=True)[:MAX_ENTRIES]
        data = dict(newest)
    with open(_file(), 'w', encoding='utf-8') as f:
        json.dump(data, f)


def _n(v):
    """رقم موحّد: '01' و'1' و' 1 ' نفس الحاجة."""
    v = str(v if v is not None else '').strip()
    return str(int(v)) if v.isdigit() else v


def _name(v):
    """اسم موحّد للمقارنة: حروف وأرقام بس (All's Fair == Alls Fair، وفروق المسافات)."""
    return re.sub(r'[\W_]+', '', str(v or '')).casefold()


def key_of(mt, site, name, season, episode):
    if (mt or 'movie') == 'episode':
        return '|'.join(['episode', site or 'arabseed', _name(name), _n(season or '1'), _n(episode or '1')])
    return '|'.join(['movie', site or 'arabseed', _name(name), '', ''])


def key(p):
    return key_of(p.get('mt'), p.get('site', 'arabseed'), p.get('sName', ''), p.get('season', '1'), p.get('episode', '1'))


def save_position(p, pos, total, now=None):
    """يسجّل المكان. >= 90% يبقى اتشاف (المكان يتصفّر). أقل من دقيقة: ماينحفظش."""
    try:
        page = p.get('page') or p.get('sUrl')  # صفحة العمل (مش رابط السيرفر)
        if not page or not p.get('sName'):
            kodi.log_error('resume: nothing saved, play data has no page/sName (keys: %s)' % ','.join(sorted(p)))
            return
        if not total or total <= 0 or pos is None:
            return
        import time
        data = _load()
        k = key(p)
        entry = data.get(k) or {}
        entry.update(site=p.get('site', 'arabseed'), name=p.get('sName', ''), mt=p.get('mt') or 'movie',
                     season=str(p.get('season', '')), episode=str(p.get('episode', '')),
                     sUrl=page, thumb=p.get('sThumbnail', ''), year=p.get('year', ''),
                     total=int(total), ts=now or int(time.time()))
        if pos / float(total) >= WATCHED_RATIO:
            entry.update(watched=True, pos=0)
        elif pos >= MIN_SECONDS:
            entry.update(watched=False, pos=int(pos))
        else:
            return
        data[k] = entry
        _write(data)
    except Exception as e:  # الحفظ مايكسرش التشغيل أبداً
        kodi.log_error('resume save: %s' % e)


def start_offset(p):
    """ثواني نبدأ منها (0 = من الأول)."""
    if not enabled():
        return 0
    entry = _load().get(key(p)) or {}
    if entry.get('watched') or int(entry.get('pos') or 0) < MIN_SECONDS:
        kodi.log('resume: nothing to resume for %s' % key(p))
        return 0
    kodi.log('resume: resuming %s at %ss' % (key(p), entry['pos']))
    return int(entry['pos'])


def progress(site, name, season='', episode='', mt='episode'):
    """(مكان، إجمالي) لو الحلقة لسه في النص، وإلا None."""
    e = _load().get(key_of(mt, site, name, season, episode)) or {}
    if e.get('watched') or int(e.get('pos') or 0) < MIN_SECONDS or not e.get('total'):
        return None
    return int(e['pos']), int(e['total'])


def is_watched(site, name, season='', episode='', mt='episode'):
    p = {'site': site, 'sName': name, 'mt': mt, 'season': season, 'episode': episode}
    return bool((_load().get(key(p)) or {}).get('watched'))


def _same(player, base):
    try:
        return player.getPlayingFile().split('|')[0] == base
    except Exception:
        return False


def track(p, stream, player=None, monitor=None):
    """يشتغل طول مدة الفيديو: يسجّل المكان كل 10 ثواني ولما الفيديو يقف."""
    import xbmc
    monitor = monitor or xbmc.Monitor()
    player = player or xbmc.Player()
    base = (stream or '').split('|')[0]
    for _ in range(40):  # استنى لحد ما الفيديو *ده* يبدأ
        if player.isPlayingVideo() and _same(player, base):
            break
        if monitor.waitForAbort(1):
            return
    else:
        kodi.log('resume: video never started, not tracking')
        return
    last = (0, 0)
    n = 0
    while True:
        try:
            if not player.isPlayingVideo() or not _same(player, base):
                break  # وقف أو بدأ فيديو تاني (الحلقة الجاية)
            last = (player.getTime(), player.getTotalTime())
        except Exception:
            break
        n += 1
        if n % SAVE_EVERY == 0:
            save_position(p, *last)
        if monitor.waitForAbort(5):
            break
    save_position(p, *last)
    kodi.log('resume: stopped at %ss of %ss' % (int(last[0]), int(last[1])))


def begin(p, stream):
    """بيشغّل التتبع في thread (من غير ما يعطّل إشارة Up Next)."""
    if not enabled():
        return
    t = threading.Thread(target=track, args=(dict(p.as_dict()) if hasattr(p, 'as_dict') else dict(p), stream))
    t.start()


def _clock(sec):
    sec = int(sec)
    return '%d:%02d:%02d' % (sec // 3600, sec % 3600 // 60, sec % 60) if sec >= 3600 else '%d:%02d' % (sec // 60, sec % 60)


def entries():
    """اللي لسه ماخلصش، الأحدث الأول. مسلسل: آخر حلقة بس لكل مسلسل."""
    out, seen = [], set()
    for e in sorted(_load().values(), key=lambda e: e.get('ts', 0), reverse=True):
        if e.get('watched') or int(e.get('pos') or 0) < MIN_SECONDS:
            continue
        show = (e.get('site'), e.get('name'), e.get('mt') == 'episode')
        if show in seen:
            continue
        seen.add(show)
        out.append(e)
    return out


def remove(p):
    """يشيل عنصر من كمّل مشاهدة. مسلسل: كل حلقاته اللي ناقصة (وإلا الحلقة اللي قبلها تطلع مكانها).
    الحلقات المتشافة بتفضل متعلّمة. Remove one title from Continue Watching."""
    try:
        data = _load()
        show = _name(p.get('sName'))
        gone = [k for k, e in data.items()
                if not e.get('watched') and e.get('site') == p.get('site')
                and _name(e.get('name')) == show and (e.get('mt') == 'episode') == (p.get('mt') == 'episode')]
        for k in gone:
            del data[k]
        _write(data)
        kodi.log('resume: removed %d entr%s for %s' % (len(gone), 'y' if len(gone) == 1 else 'ies', p.get('sName')))
        kodi.notify('MatrixV3', kodi.t(30169))
        import xbmc
        xbmc.executebuiltin('Container.Refresh')
    except Exception as e:
        kodi.log_error('resume remove: %s' % e)


def _row(e):
    """صف واحد بنوعه الصح (movie / episode) وبـ resume point لـ Kodi."""
    from resources.lib import items, playback
    mode = playback.mode() if playback.mode() != 'list' else 'auto'
    base = sys.argv[0] if sys.argv and sys.argv[0] else 'plugin://%s/' % kodi.ADDON_ID
    ep = e.get('mt') == 'episode'
    url = params.build_url(base, site=e['site'], action='pick', mode=mode, sUrl=e['sUrl'], sName=e['name'],
                           sThumbnail=e.get('thumb', ''), year=e.get('year', ''), mt=e['mt'],
                           season=e.get('season', ''), episode=e.get('episode', ''))
    title = e['name'] + (' - S%sE%s' % (e.get('season'), e.get('episode')) if ep else '')
    pct = int(100.0 * e['pos'] / e['total']) if e.get('total') else 0
    row = items.Item(title, url, poster=e.get('thumb', ''), year=e.get('year', ''),
                     mediatype='episode' if ep else 'movie', is_folder=False,
                     season=e.get('season', '') if ep else '', episode=e.get('episode', '') if ep else '',
                     tvshowtitle=e['name'] if ep else '')
    row.plot = '%s | %d%%' % (_clock(e['pos']), pct)
    row.resume = (e['pos'], e.get('total', 0))
    row.menu = [(kodi.t(30168), params.build_url(base, action='continue_remove', site=e['site'], sName=e['name'],
                                                 mt=e['mt'], season=e.get('season', ''), episode=e.get('episode', '')))]
    return row


def _enrich(rows, entries_):
    """TMDb زي باقي القوائم: بوستر، fanart، clearlogo، قصة. الأفلام مرة، والحلقات لكل مسلسل/موسم."""
    from resources.lib import meta
    progress = {id(r): r.plot for r in rows}
    movies = [r for r in rows if r.mediatype == 'movie']
    meta.add_tmdb(movies)
    groups = {}
    for r, e in zip(rows, entries_):
        if r.mediatype == 'episode':
            groups.setdefault((e['name'], e.get('year', ''), e.get('season', '')), []).append((r, e))
    for (name, year, season), pairs in groups.items():
        rs = [r for r, _ in pairs]
        before = {id(r): r.title for r in rs}
        meta.safe_decorate(rs, name, year, season if str(season).isdigit() else None)
        for r in rs:
            if r.title != before[id(r)]:  # TMDb غيّر العنوان لاسم الحلقة: نحط اسم المسلسل قدامه
                r.title = '%s - %s' % (name, r.title)
    for r in rows:  # التقدم يفضل أول سطر في القصة
        r.plot = progress[id(r)] + ('\n' + r.plot if r.plot and r.plot != progress[id(r)] else '')


def show(p=None):
    """كمّل مشاهدة. لو فيه أفلام ومسلسلات: قسمين (كل واحد بنوعه). type=movie|episode يفلتر."""
    from resources.lib import icons, items
    kind = p.get('type', '') if p else ''
    ents = entries()
    if kind:
        ents = [e for e in ents if (e.get('mt') == 'episode') == (kind == 'episode')]
    elif any(e.get('mt') == 'episode' for e in ents) and any(e.get('mt') != 'episode' for e in ents):
        base = sys.argv[0] if sys.argv and sys.argv[0] else 'plugin://%s/' % kodi.ADDON_ID
        items.directory([
            items.Item(kodi.t(30152), params.build_url(base, action='continue', type='movie'), icon=icons.media('movies')),
            items.Item(kodi.t(30153), params.build_url(base, action='continue', type='episode'), icon=icons.media('series'))])
        return
    rows = [_row(e) for e in ents]
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30145))
    try:
        _enrich(rows, ents)
    except Exception as e:
        kodi.log_error('resume enrich: %s' % e)
    only_ep = bool(rows) and all(r.mediatype == 'episode' for r in rows)
    items.directory(rows, content='episodes' if only_ep else 'movies')
