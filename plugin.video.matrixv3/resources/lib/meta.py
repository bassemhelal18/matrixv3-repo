# -*- coding: utf-8 -*-
"""meta.py - بيانات الفيلم/الحلقة اللي بتفضل مع الرابط لحد التشغيل.
Metadata that travels in the URL from the list row down to the play
action, so the played item carries the REAL title (never the quality).
"""
from concurrent.futures import ThreadPoolExecutor

from resources.lib import kodi, tmdb

# المفاتيح اللي بتتنقل بين الشاشات
KEYS = ('sName', 'sThumbnail', 'year', 'mt', 'season', 'episode', 'splot', 'page', 'tmdb_id')


def carry(p, **extra):
    """يرجع قيم الميتاداتا الحالية + أي إضافات (للدمج في عنوان الصف الجاي)."""
    out = {k: p.get(k, '') for k in KEYS if p.get(k, '')}
    out.update({k: v for k, v in extra.items() if v not in (None, '')})
    return out


FACT_KEYS = ('rating', 'votes', 'duration', 'genre', 'studio', 'cast', 'imdbnumber',
             'originaltitle', 'premiered')


def facts(m):
    """بيانات TMDb الإضافية اللي بتنزل في info الصف (تقييم، أصوات، نوع، أبطال...)."""
    out = {k: m[k] for k in FACT_KEYS if m.get(k)}
    if m.get('imdb_id'):
        out['imdbnumber'] = m['imdb_id']
    uid = {}
    if m.get('id'):
        uid['tmdb'] = m['id']
    if m.get('imdb_id'):
        uid['imdb'] = m['imdb_id']
    if uid:
        out['uniqueids'] = uid
    return out


def add_tmdb(rows):
    """بوستر/قصة/clearlogo/معرّف TMDb لكل صف (بالتوازي، والكاش أسبوع)."""
    if not tmdb.enabled() or not rows:
        return
    def one(r):
        try:
            return tmdb.enrich(r.title, r.year, 'tv' if r.mediatype == 'tvshow' else 'movie')
        except Exception:
            return {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        metas = list(pool.map(one, rows))
    for r, m in zip(rows, metas):
        if m:
            r.plot = m.get('plot') or r.plot
            r.poster = m.get('poster') or r.poster
            r.fanart = m.get('fanart', '')
            r.clearlogo = m.get('clearlogo', '')
            r.tmdb_id = m.get('id', '')
            r.year = r.year or m.get('year', '')
            r.extra.update(facts(m))


def safe_decorate(rows, name, year='', season=None):
    """TMDb اختياري: لو فشل في أي حتة، الصفوف تفضل من الموقع زي ما هي."""
    try:
        decorate_series(rows, name, year, season)
    except Exception as e:
        kodi.log_error('TMDb decorate failed (rows kept from site): %s' % e)


def decorate_series(rows, name, year='', season=None):
    """صفوف المواسم/الحلقات بشكل TMDb Helper: بوستر موسم، اسم، قصة، صورة حلقة،
    تاريخ العرض، تقييم. الرابط يفضل من الموقع (هو اللي بيتشغل)."""
    try:
        m = tmdb.enrich(name, year, 'tv') if tmdb.enabled() else {}
        tv_id = m.get('id', '')
        by_season = tmdb.seasons(tv_id) if tv_id and season is None else {}
        by_ep = tmdb.episodes(tv_id, season) if tv_id and season is not None else {}
    except Exception:
        m, tv_id, by_season, by_ep = {}, '', {}, {}
    for r in rows:
        r.tvshowtitle = name
        if m:
            r.plot = m.get('plot') or r.plot
            r.poster = m.get('poster') or r.poster
            r.fanart = m.get('fanart', '')
            r.clearlogo = m.get('clearlogo', '')
            r.tmdb_id = tv_id
            r.extra.update(facts(m))
        if r.mediatype == 'season' and str(r.season).isdigit():
            se = by_season.get(int(r.season))
            if se:
                r.title = se['name'] or r.title
                r.plot = se['plot'] or r.plot
                r.poster = se['poster'] or r.poster
                if se['aired']:
                    r.extra['premiered'] = se['aired']
        if r.mediatype == 'episode' and str(r.episode).isdigit():
            ep = by_ep.get(int(r.episode))
            if ep:
                r.title = '%d. %s' % (int(r.episode), ep['name']) if ep['name'] else r.title
                r.plot = ep['plot'] or r.plot
                r.thumb = ep['thumb']
                if ep['name']:
                    r.extra['title'] = ep['name']
                if ep['aired']:
                    r.extra['aired'] = ep['aired']
                if ep['rating']:
                    r.extra['rating'] = float(ep['rating'])
                if ep['duration']:
                    r.extra['duration'] = ep['duration']


def for_play(p):
    """قاموس ميتاداتا كامل للتشغيل. القصة: الحلقة ثم الموسم ثم المسلسل ثم وصف الموقع."""
    title = p.get('sName', '') or p.get('title', '')
    mt = p.get('mt', '') or 'movie'
    m = {'title': title, 'year': p.get('year', ''), 'mediatype': mt,
         'poster': p.get('sThumbnail', ''), 'season': p.get('season', ''),
         'episode': p.get('episode', ''), 'plot': p.get('splot', '')}
    if mt == 'episode':
        m['tvshowtitle'] = title
        m['title'] = 'Episode %s' % m['episode'] if m['episode'] else title
    kind = 'tv' if mt == 'episode' else 'movie'
    try:
        if p.get('tmdb_id'):  # الـid الحقيقي من TMDb Helper: من غير تخمين بالاسم
            found = tmdb.enrich_id(p.get('tmdb_id'), kind)
            if found:
                found['id'] = str(p.get('tmdb_id'))
        else:
            found = {}
        found = found or tmdb.enrich(title, m['year'], kind)
    except Exception:
        found = {}
    if not found and p.get('tmdb_id'):  # TMDb مش متاح: على الأقل الـid نفسه
        m['tmdb_id'] = str(p.get('tmdb_id'))
    if not found and mt == 'episode' and not m.get('tmdb_id'):  # البحث بالاسم فشل: استخدم id المحفوظ من قايمة الحلقات
        try:
            from resources.lib import upnext
            cid = upnext.cached_tmdb(p.get('site', 'arabseed'), title)
            if cid:
                m['tmdb_id'] = cid
        except Exception:
            pass
    if found:
        m['plot'] = found.get('plot') or m['plot']
        m['poster'] = found.get('poster') or m['poster']
        m['fanart'] = found.get('fanart', '')
        m['clearlogo'] = found.get('clearlogo', '')
        m['tmdb_id'] = found.get('id', '')
        for k in ('rating', 'votes', 'duration', 'genre', 'studio', 'cast', 'imdb_id',
                  'originaltitle', 'premiered'):
            if found.get(k):
                m[k] = found[k]
        m['year'] = m['year'] or found.get('year', '')
        if not m.get('genre'):  # احتياطي لو الرد ناقص
            try:
                m.update({k: v for k, v in tmdb.details(found.get('id'), 'tv' if mt == 'episode' else 'movie').items() if v})
            except Exception:
                pass
        if mt == 'episode' and str(m['season']).isdigit():
            try:
                se = tmdb.seasons(found.get('id')).get(int(m['season'])) or {}
                m['plot'] = se.get('plot') or m['plot']
                m['poster'] = se.get('poster') or m['poster']
            except Exception:
                pass
        if mt == 'episode' and str(m['episode']).isdigit():
            try:
                ep = tmdb.episodes(found.get('id'), m['season']).get(int(m['episode'])) or {}
            except Exception:
                ep = {}
            if ep:
                m['title'] = ep.get('name') or m['title']
                m['plot'] = ep.get('plot') or m['plot']
                m['poster'] = ep.get('thumb') or m['poster']
                for k in ('aired', 'rating', 'duration'):
                    if ep.get(k):
                        m[k] = ep[k]
                if ep.get('rating'):
                    m['votes'] = 0  # أصوات المسلسل مش بتاعة الحلقة
    if p.get('tmdb_id') and mt == 'episode':  # تجربة: TMDb Helper والسكين بيدوروا بالاسم الإنجليزي
        try:
            en = tmdb.english_name(p.get('tmdb_id'), 'tv')
        except Exception:
            en = ''
        if en:
            m['tvshowtitle'] = en
            m['originaltitle'] = m.get('originaltitle') or en
    if p.get('tmdb_id'):
        kodi.log('meta: tmdb %s id=%s title=%s plot=%s art=%s' % (
            'ok' if found else 'empty', m.get('tmdb_id', ''), m.get('tvshowtitle') or m.get('title', ''),
            'yes' if m.get('plot') else 'no', 'yes' if m.get('poster') or m.get('fanart') else 'no'))
    return m


def item_fields(m):
    """نفس الميتاداتا على صف السيرفر (Kodi ساعات بيحتفظ بالصف اللي اتضغط)."""
    extra = facts(m)
    if m.get('aired'):
        extra['aired'] = m['aired']
    extra['title'] = m.get('title', '')
    return dict(plot=m.get('plot', ''), poster=m.get('poster', ''), fanart=m.get('fanart', ''),
                clearlogo=m.get('clearlogo', ''), tmdb_id=m.get('tmdb_id', ''),
                tvshowtitle=m.get('tvshowtitle', ''), season=m.get('season', ''),
                episode=m.get('episode', ''), mediatype=m.get('mediatype', ''),
                year=m.get('year', ''), extra=extra)
