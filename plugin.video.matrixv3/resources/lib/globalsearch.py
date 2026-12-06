# -*- coding: utf-8 -*-
"""globalsearch.py - بحث واحد في كل المواقع الشغالة.
One search box for every ENABLED site. Each site already has a `search` route that asks for text with
kodi.keyboard and draws rows with items.directory. We ask for the text once, run each site's own
search route in its own thread (feeding it the text and catching its rows instead of drawing them),
then show one merged list: grouped by site order, each title marked with the site name.
A site that is slow (> TIMEOUT s), fails, or finds nothing is simply skipped (and logged).
"""
import threading
import time

from resources.lib import http, items, kodi, params, router, sitecfg

TIMEOUT = 30  # ثواني لكل الموقع
_tl = threading.local()  # الكاتش لكل thread لوحده
_orig = {}


def _install():
    """بديل keyboard / directory / notify بيشتغل جوه threads البحث بس؛ برا كده بيكمّل للأصلي."""
    if _orig:
        return
    _orig.update(keyboard=kodi.keyboard, directory=items.directory, notify=kodi.notify,
                 notify_error=kodi.notify_error, end_failed=items.end_failed)

    def keyboard(heading=''):
        return _tl.text if getattr(_tl, 'cap', None) is not None else _orig['keyboard'](heading)

    def directory(rows, content='videos'):
        if getattr(_tl, 'cap', None) is not None:
            _tl.cap.extend(rows)
        else:
            _orig['directory'](rows, content)

    def quiet(name):
        def fn(*a, **kw):
            if getattr(_tl, 'cap', None) is None:
                return _orig[name](*a, **kw)
        return fn
    kodi.keyboard, items.directory = keyboard, directory
    kodi.notify, kodi.notify_error, items.end_failed = quiet('notify'), quiet('notify_error'), quiet('end_failed')


def _run_site(site, text, out):
    rows = []
    _tl.cap, _tl.text = rows, text
    t0 = time.time()
    try:
        fn = router.ROUTES.get((site['id'], 'search'))
        if fn:
            fn(params.Params('?site=%s&action=search' % site['id']))
    except Exception as e:
        kodi.log_error('gsearch: %s failed: %s' % (site['id'], str(e)[:120]))
    finally:
        _tl.cap = None
    out[site['id']] = (rows, time.time() - t0)


def search_all(text, sites=None, timeout=TIMEOUT):
    """[(site, [rows])] لكل موقع رجّع نتايج، بترتيب المواقع. rows = أفلام/مسلسلات بس (من غير صفوف الصفحة التالية)."""
    _install()
    http.fast_skip[0] = True  # موقع رد بفحص Cloudflare قريب: نتخطاه بسرعة
    sites = sites if sites is not None else sitecfg.enabled_sites()
    out, threads = {}, []
    for s in sites:
        t = threading.Thread(target=_run_site, args=(s, text, out), daemon=True)
        t.start()
        threads.append(t)
    deadline = time.time() + timeout
    for t in threads:
        t.join(max(0.1, deadline - time.time()))
    result = []
    for s in sites:
        got = out.get(s['id'])
        if got is None:
            kodi.log('gsearch: %s timed out (> %ds), skipped' % (s['id'], timeout))
            continue
        rows = [r for r in got[0] if r.mediatype in ('movie', 'tvshow')]
        kodi.log('gsearch: %s %d results in %.1fs' % (s['id'], len(rows), got[1]))
        if rows:
            result.append((s, rows))
    return result


def show(p=None):
    """القائمة الرئيسية > بحث: كلمة واحدة، كل المواقع الشغالة، قايمة واحدة."""
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        items.end_failed()
        return
    _install()
    merged = []
    for s, rows in search_all(text):
        tag = kodi.t(s['label'])
        for r in rows:
            r.suffix = '  [%s]' % tag  # على الاسم المعروض بس؛ title والميتاداتا (mediatype/tvshowtitle/year/tmdb) نضيفة
            if r.mediatype == 'tvshow' and not r.tvshowtitle:
                r.tvshowtitle = r.title
            merged.append(r)
    if not merged:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    kinds = {r.mediatype for r in merged}
    # نوع المحتوى بتاع القايمة: كله مسلسلات = tvshows، غير كده movies (كل صف شايل mediatype بتاعه)
    items.directory(merged, content='tvshows' if kinds == {'tvshow'} else 'movies')
