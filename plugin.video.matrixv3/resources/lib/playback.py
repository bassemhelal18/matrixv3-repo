# -*- coding: utf-8 -*-
"""playback.py - التشغيل: اختيار السيرفر (list / dialog / auto) + Up Next.
How a hoster is picked on play, set in settings (playback.mode):
  list   -> the row opens a directory of servers (default)
  dialog -> a select dialog, the chosen server plays
  auto   -> try servers in order, the first that resolves plays (fallback to next)
"""
import re

import time

from resources.lib import failover, http, items, kodi, logsafe, meta, resolve, resume, subtitles, upnext

# نوع السيرفر -> دالة بترجّع رابط التشغيل ('' لو فشل). المواقع بتضيف أنواعها هنا.
STREAMERS = {'play': resolve.resolve_stream}
MAX_AUTO_TRIES = 8
BAD_CODES = (401, 403, 404, 410, http.SLOW)  # السيرفر قال لأ: انقل للي بعده


def mode():
    m = kodi.setting('playback.mode', 'list')
    return m if m in ('list', 'dialog', 'auto') else 'list'


def row_target():
    """(action, is_folder) لصف فيلم/حلقة حسب وضع التشغيل."""
    return ('hosts', True) if mode() == 'list' else ('pick', False)


def start(stream, p, fallbacks=None):
    """يسلّم الرابط لـ Kodi بميتاداتا كاملة + ترجمة، وبعدين يبعت إشارة Up Next.
    fallbacks = (اسم السيرفر، السيرفرات اللي بعده، فحص؟) في Auto: لو الفيديو وقع وسط التشغيل بنجرّب اللي بعده."""
    start_at = resume.start_offset(p)  # كمّل من مكان التوقف
    if start_at:
        kodi.notify('MatrixV3', kodi.t(30144).replace('%s', resume._clock(start_at)))
    mv = meta.for_play(p)
    subs = subtitles.fetch(mv.get('imdb_id', ''), 'series' if (p.get('mt') or '') == 'episode' else 'movie',
                           p.get('season', ''), p.get('episode', ''))  # '' لو مفيش: عادي
    items.resolve_and_play(stream, p.get('title', ''), mv, start_at, subtitles=subs)
    resume.begin(p, stream)  # تتبع المكان (thread)
    upnext.signal(p, stream)
    if fallbacks is not None:
        label, rest, verify = fallbacks

        def play_next(new_stream):  # بيبدّل الفيديو في نفس المكان ونفس الحلقة
            import xbmc
            xbmc.Player().play(new_stream, items.make_listitem(new_stream, p.get('title', ''), mv, start_at, subs))
            resume.begin(p, new_stream)
        failover.watch(stream, label, rest, lambda l, k, u: _check(l, k, u, verify), play_next)


def _check(label, kind, url, verify):
    """سيرفر واحد للتشغيل الاحتياطي: يتحلّ ويتفحص. ترجع الرابط، أو '' لو مش شغال."""
    stream = _stream_for(kind, url)
    if not stream:
        kodi.log_error('pick(auto): %s did not resolve' % label)
        kodi.trace('failover check: %s host=%s RESULT=no link' % (label, logsafe.host_of(url)))
        return ''
    if verify:
        code = http.probe(stream)
        if code in BAD_CODES:
            kodi.log_error('pick(auto): %s resolved but the server answered %s' % (label, 'too slowly (no data in time)' if code == http.SLOW else 'HTTP %s' % code))
            kodi.trace('failover check: %s stream_host=%s RESULT=refused status=%s' % (label, logsafe.host_of(stream), code))
            return ''
    kodi.trace('failover check: %s stream_host=%s RESULT=ok' % (label, logsafe.host_of(stream)))
    return stream


RETRY_TRIES = 4  # سيرفرات نفس الفيلم اللي بنجرّبها قبل التشغيل لو الأول رفض (مش كلهم عشان الانتظار ميطولش)


def first_working(candidates, limit=RETRY_TRIES):
    """candidates = [(label, kind, url)] بالترتيب. بيرجّع (label, stream) لأول سيرفر يتحلّ والفحص قبل التشغيل
    ماترفضوش (SSL/اتصال/404...)، أو None. ده قبل ما Kodi يبدأ، فمابيغيّرش السيرفر وسط التشغيل."""
    for label, kind, url in candidates[:limit]:
        stream = _stream_for(kind, url)
        if not stream:
            kodi.log_error('retry: %s did not resolve' % label)
            continue
        code = http.probe(stream)
        if not http.refused(code):
            kodi.log('retry: %s opens (probe %s), playing it' % (label, code or 'unknown'))
            return label, stream
        kodi.log_error('retry: %s refused before start (%s), trying the next one' % (label, 'no connection' if not code else 'HTTP %s' % code))
    return None


def _stream_for(kind, url):
    try:
        return STREAMERS[kind](url)
    except Exception as e:  # سيرفر واحد بايظ ماينفعش يوقّف الباقي
        kodi.log_error('server %s failed: %s' % (url, e))
        kodi.trace('resolve FAILED kind=%s host=%s error=%s' % (kind, logsafe.host_of(url), str(e)[:120]))
        return ''


def quality_of(label):
    """الجودة من آخر اسم السيرفر ('voe.sx - 480' أو '1080p') أو 0 لو مش معروفة."""
    m = re.search(r'(\d{3,4})\s*[pP]?\s*$', label or '')
    return int(m.group(1)) if m else 0


def order_by_quality(servers, want):
    """ترتيب Auto: الجودة المطلوبة الأول، وبعدها الأقل منها (الأقرب فالأقرب)، وبعدها الأعلى،
    والجودة المجهولة في الآخر. want = 'site' يسيب ترتيب الموقع زي ما هو. الترتيب ثابت جوه نفس الجودة."""
    if not str(want).isdigit():
        return list(servers)
    w = int(want)

    def rank(s):
        q = quality_of(s[0])
        if not q:
            return (3, 0)
        return (0, 0) if q == w else (1, -q) if q < w else (2, q)
    return sorted(servers, key=rank)


def pick_and_play(servers, p, how):
    """servers = [(label, kind, url)]. يختار ويشغّل، أو يبلّغ الفشل."""
    chosen = list(servers)
    t0 = time.time()
    kodi.trace('pick: how=%s servers=%d list=%s' % (how, len(servers), [(l, logsafe.host_of(u)) for l, _, u in servers]))
    if how == 'dialog':
        import xbmcgui
        i = xbmcgui.Dialog().select(kodi.t(30131), [s[0] for s in chosen])
        if i < 0:  # المستخدم قفل القايمة
            items.fail_resolved()
            return
        chosen = [chosen[i]]
    else:
        chosen = order_by_quality(chosen, kodi.setting('playback.quality', 'site'))[:MAX_AUTO_TRIES]
    kodi.trace('pick: trying order=%s (max %d)' % ([l for l, _, _ in chosen], MAX_AUTO_TRIES))
    verify = how == 'auto' and kodi.setting('playback.verify', 'true') != 'false'
    blocked = None  # أول رابط اتحلّ بس السيرفر رفضه (403...): آخر احتياطي لو كله اترفض
    for n, (label, kind, url) in enumerate(chosen, 1):
        kodi.log('pick(%s): trying %d/%d %s' % (how, n, len(chosen), label))
        kodi.trace('pick try %d/%d label=%s host=%s kind=%s' % (n, len(chosen), label, logsafe.host_of(url), kind))
        stream = _stream_for(kind, url)
        if stream:
            kodi.trace('pick resolved label=%s stream_host=%s ms=%d' % (label, logsafe.host_of(stream), _ms(t0)))
            if verify:
                code = http.probe(stream)  # الرابط اتحلّ، بس هل السيرفر هيفتحه فعلاً؟
                if code in BAD_CODES:
                    kodi.log_error('pick(auto): %s resolved but the server answered %s, trying the next one' % (label, 'too slowly (no data in time)' if code == http.SLOW else 'HTTP %s' % code))
                    kodi.trace('pick result label=%s FAILED probe status=%s, next server' % (label, code))
                    blocked = blocked or (label, stream)
                    continue
                kodi.log('pick(auto): %s probe HTTP %s' % (label, code or 'unknown'))
                kodi.trace('pick result label=%s PASSED probe status=%s' % (label, code or 'unknown'))
            kodi.trace('pick: playing label=%s host=%s after %d tries ms=%d' % (label, logsafe.host_of(stream), n, _ms(t0)))
            start(stream, p, fallbacks=(label, chosen[n:], verify) if how == 'auto' else None)
            return
        kodi.log_error('pick(%s): %s did not resolve' % (how, label))
        kodi.trace('pick result label=%s FAILED did not resolve (host=%s)' % (label, logsafe.host_of(url)))
    kodi.trace('pick: no server gave a link ms=%d blocked_fallback=%s' % (_ms(t0), bool(blocked)))
    if blocked:  # كله اترفض في الفحص: جرّب أول واحد برضو (الفحص ممكن يكون غلطان)
        kodi.log_error('pick(auto): every server was refused by the probe, playing the first anyway')
        start(blocked[1], p, fallbacks=(blocked[0], [], verify))
        return
    kodi.notify_error(kodi.t(30053))  # مفيش رابط شغال
    items.fail_resolved()


def _ms(t0):
    return int((time.time() - t0) * 1000)


def play(p):
    """action=play: رابط واحد."""
    url = p.require('url')
    stream = _stream_for('play', url)
    if not stream:
        kodi.log_error('play: no stream for %s' % url)
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    kodi.log('play: %s -> %s' % (url, stream.split('|')[0][:120]))
    start(stream, p)
