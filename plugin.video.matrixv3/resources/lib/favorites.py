# -*- coding: utf-8 -*-
"""favorites.py - قائمتي: أعمال محفوظة محلياً من غير حساب.
"My List": long-press any movie/series row -> Add to My List. The entry
keeps the row's own plugin URL, so opening it later behaves exactly like
opening it from its site (folder or play, same playback mode at the time).
Stored in favorites.json in the profile folder. No account, no cloud.
"""
import hashlib
import json
import os
import sys

from resources.lib import kodi, params

MAX_ENTRIES = 100
_cache = {'mtime': 0.0, 'data': None}  # قراءة واحدة للملف طول ما ماتغيرش


def _file():
    return os.path.join(kodi.profile_path(), 'favorites.json')


def _load():
    try:
        m = os.path.getmtime(_file())
    except OSError:
        _cache.update(mtime=0.0, data={})
        return {}
    if _cache['data'] is None or _cache['mtime'] != m:
        try:
            with open(_file(), encoding='utf-8') as f:
                raw = json.load(f)
        except (OSError, ValueError):
            raw = {}
        _cache.update(mtime=m, data={k: v for k, v in raw.items() if isinstance(v, dict)})
    return _cache['data']


def _write(data):
    if len(data) > MAX_ENTRIES:  # الأقدم يتشال الأول
        newest = sorted(data.items(), key=lambda kv: kv[1].get('ts', 0), reverse=True)[:MAX_ENTRIES]
        data = dict(newest)
    with open(_file(), 'w', encoding='utf-8') as f:
        json.dump(data, f)
    _cache['data'] = None  # أول قراءة جاية تجيب الجديد


def key_of(open_url):
    """مفتاح ثابت من رابط فتح العمل (نفس الصف = نفس المفتاح)."""
    return hashlib.sha1((open_url or '').encode('utf-8')).hexdigest()


def is_fav(open_url):
    return key_of(open_url) in _load()


def add(p):
    """يضيف عمل لقائمتي (من قايمة الضغط المطوّل). مكرر = تحديث، مش نسخة تانية."""
    try:
        open_url = p.get('open')
        title = p.get('title')
        if not open_url or not title:
            kodi.log_error('favorites add: missing open/title (keys: %s)' % ','.join(sorted(p.as_dict())))
            return
        import time
        data = _load()
        data[key_of(open_url)] = {'open': open_url, 'title': title, 'thumb': p.get('thumb', ''),
                                  'year': p.get('year', ''), 'mt': p.get('mt', 'movie'),
                                  'folder': p.get('folder', '1'), 'ts': int(time.time())}
        _write(data)
        kodi.log('favorites: added %s (%s)' % (title, p.get('mt')))
        kodi.notify('MatrixV3', kodi.t(30243))
    except Exception as e:
        kodi.log_error('favorites add: %s' % e)


def remove(p):
    """يشيل عمل من قائمتي ويعمل refresh للقايمة."""
    try:
        data = _load()
        gone = data.pop(key_of(p.get('open')), None)
        _write(data)
        kodi.log('favorites: removed %s' % (gone or {}).get('title', '?'))
        kodi.notify('MatrixV3', kodi.t(30244))
        import xbmc
        xbmc.executebuiltin('Container.Refresh')
    except Exception as e:
        kodi.log_error('favorites remove: %s' % e)


def _row(e):
    """صف واحد في قائمتي: نفس رابط فتحه الأصلي (يفتح زي ما كان في موقعه)."""
    from resources.lib import items
    row = items.Item(e['title'], e['open'], poster=e.get('thumb', ''), year=e.get('year', ''),
                     mediatype=e.get('mt', 'movie'), is_folder=e.get('folder', '1') != '0')
    return row  # قايمة الضغط (ضيف/شيل) بتتضاف لوحدها في items._to_listitem


def show(p=None):
    """قائمتي: الأحدث إضافة الأول."""
    from resources.lib import items
    rows = [_row(e) for e in sorted(_load().values(), key=lambda e: e.get('ts', 0), reverse=True)]
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30245))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


def menu_for(it):
    """(نص، رابط RunPlugin) لقايمة الضغط على صف فيلم/مسلسل، أو None.
    items.py بينده هنا لكل صف mediatype فيه movie/tvshow."""
    if it.mediatype not in ('movie', 'tvshow') or not it.url.startswith('plugin://'):
        return None
    base = sys.argv[0] if sys.argv and sys.argv[0] else 'plugin://%s/' % kodi.ADDON_ID
    if is_fav(it.url):
        return (kodi.t(30242), params.build_url(base, action='fav_remove', open=it.url))
    return (kodi.t(30241), params.build_url(base, action='fav_add', open=it.url, title=it.title,
                                            thumb=it.poster or it.thumb, year=it.year,
                                            mt=it.mediatype, folder='1' if it.is_folder else '0'))
