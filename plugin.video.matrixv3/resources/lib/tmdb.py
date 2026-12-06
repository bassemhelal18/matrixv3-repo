# -*- coding: utf-8 -*-
"""tmdb.py - بيانات TMDb: بوستر، خلفية، قصة، clearlogo، ومعرّف TMDb.
TMDb metadata in one small module. enrich(title, year, kind) returns a
dict (id, plot, poster, fanart, clearlogo) or {}. Results are cached on
disk for a week; every failure returns {} so listings never break.
The key is a setting (tmdb.apikey); 'builtin' means the key V2 already shipped.
"""
import json
import re
from urllib.parse import quote

from resources.lib import http, kodi

API = 'https://api.themoviedb.org/3/'
IMG = 'https://image.tmdb.org/t/p/'
V2_KEY = '86dd18b04874d9c94afadde7993d94e3'  # نفس مفتاح V2
WEEK = 7 * 24 * 60


def enabled():
    return kodi.setting('tmdb.enabled', 'true') != 'false'


def _get(path, query='', lang=None):
    key = kodi.setting('tmdb.apikey', '')
    if key in ('', 'builtin'):
        key = V2_KEY  # الافتراضي: مفتاح V2
    lang = lang or kodi.setting('tmdb.lang', 'ar')
    url = '%s%s?api_key=%s&language=%s%s' % (API, path, key, lang, query)
    try:
        return json.loads(http.fetch(url, cache_minutes=WEEK))
    except (http.FetchError, ValueError):
        return {}


def _size(setting, default):
    return IMG + kodi.setting(setting, default)


def enrich(title, year='', kind='movie'):
    """kind = movie | tv. يرجع {} لو مفيش نتيجة."""
    if not enabled() or not title:
        return {}
    q = '&query=' + quote(title) + ('&year=%s' % year if year and kind == 'movie' else '')
    found = _get('search/' + kind, q).get('results') or []
    if not found:
        return {}
    return enrich_id(found[0]['id'], kind, found[0])


def enrich_id(tmdb_id, kind='movie', hit=None):
    """نفس enrich بس بالـ id الجاهز (من TMDb Helper) من غير بحث بالاسم."""
    if not enabled() or not tmdb_id:
        return {}
    hit = dict(hit or {}, id=tmdb_id)
    d = _get('%s/%s' % (kind, hit['id']),
             '&append_to_response=credits,external_ids,images&include_image_language=ar,en,null')
    if not d and len(hit) <= 1:  # TMDb ماردش
        return {}
    plot = d.get('overview') or hit.get('overview', '')
    if not plot:  # قصة فاضية بالعربي: جرّب الإنجليزي
        plot = (_get('%s/%s' % (kind, hit['id']), '', lang='en').get('overview') or '')
    out = {'id': str(hit['id']), 'plot': plot}
    poster = d.get('poster_path') or hit.get('poster_path')
    back = d.get('backdrop_path') or hit.get('backdrop_path')
    if poster:
        out['poster'] = _size('tmdb.poster', 'w500') + poster
    if back:
        out['fanart'] = _size('tmdb.backdrop', 'w1280') + back
    if kodi.setting('tmdb.clearlogo', 'true') != 'false':
        logos = (d.get('images') or {}).get('logos') or []
        if logos:
            out['clearlogo'] = IMG + 'w500' + logos[0]['file_path']
    out.update(_facts(d, kind))
    return out


def _facts(d, kind):
    """باقي بيانات TMDb: سنة، تقييم، أصوات، تصنيف، استوديو، أبطال، مدة، IMDb، العنوان الأصلي."""
    out = {}
    date = d.get('release_date') or d.get('first_air_date') or ''
    if date[:4].isdigit():
        out['year'] = date[:4]
        out['premiered'] = date
    if d.get('vote_average'):
        out['rating'] = d['vote_average']
        out['votes'] = int(d.get('vote_count') or 0)
    run = d.get('runtime') or ((d.get('episode_run_time') or [0])[0])
    if run:
        out['duration'] = int(run) * 60
    imdb = d.get('imdb_id') or (d.get('external_ids') or {}).get('imdb_id')
    if imdb:
        out['imdb_id'] = imdb
    orig = d.get('original_title') or d.get('original_name')
    if orig:
        out['originaltitle'] = orig
    studios = [n.get('name') for n in (d.get('networks') or [])] + \
              [c.get('name') for c in (d.get('production_companies') or [])]
    genres = [g.get('name') for g in (d.get('genres') or []) if g.get('name')]
    if genres:
        out['genre'] = genres
    if [x for x in studios if x]:
        out['studio'] = [x for x in studios if x][:3]
    cast = [{'name': c.get('name', ''), 'role': c.get('character', ''), 'order': i,
             'thumb': (IMG + 'w185' + c['profile_path']) if c.get('profile_path') else ''}
            for i, c in enumerate((d.get('credits') or {}).get('cast') or []) if i < 12]
    if cast:
        out['cast'] = cast
    return out


def seasons(tv_id):
    """{رقم الموسم: {name, plot, poster, aired}} من TMDb (الكاش أسبوع)."""
    if not enabled() or not tv_id:
        return {}
    out = {}
    for se in _get('tv/%s' % tv_id).get('seasons') or []:
        out[se.get('season_number')] = {
            'name': se.get('name', ''), 'plot': se.get('overview', ''),
            'aired': se.get('air_date') or '',
            'poster': (_size('tmdb.poster', 'w500') + se['poster_path']) if se.get('poster_path') else ''}
    return out


def episodes(tv_id, season):
    """{رقم الحلقة: {name, plot, thumb, aired, rating, duration}} لموسم واحد."""
    if not enabled() or not tv_id or not str(season).isdigit():
        return {}
    out = {}
    for ep in _get('tv/%s/season/%s' % (tv_id, season)).get('episodes') or []:
        out[ep.get('episode_number')] = {
            'name': ep.get('name', ''), 'plot': ep.get('overview', ''),
            'aired': ep.get('air_date') or '', 'rating': ep.get('vote_average') or 0,
            'duration': int(ep.get('runtime') or 0) * 60,
            'thumb': (IMG + 'w500' + ep['still_path']) if ep.get('still_path') else ''}
    return out


def _arabic(text):
    return bool(re.search(r'[\u0600-\u06FF]', text or ''))


def names(tmdb_id, kind='tv'):
    """أسماء العمل للبحث في الموقع (من غير تكرار).
    الفيلم العربي (لغته الأصلية ar أو اسمه الأصلي عربي): العربي الأول ثم الإنجليزي.
    غير كده: الإنجليزي ثم الأصلي ثم العربي في الآخر."""
    out = []
    if not enabled() or not tmdb_id:
        return out
    tk, ok = ('name', 'original_name') if kind == 'tv' else ('title', 'original_title')
    en = _get('%s/%s' % (kind, tmdb_id), '', lang='en')
    ar = _get('%s/%s' % (kind, tmdb_id), '', lang='ar-EG')
    cfg = _get('%s/%s' % (kind, tmdb_id))  # بلغة الإعداد
    orig = (en.get(ok) or ar.get(ok) or '').strip()
    arabic = [(d.get(tk) or '').strip() for d in (ar, cfg)]
    arabic = [v for v in arabic if _arabic(v)]
    if _arabic(orig):
        arabic.insert(0, orig)
    rest = [(en.get(tk) or '').strip(), orig, (cfg.get(tk) or '').strip()]
    is_ar = (en.get('original_language') or ar.get('original_language')) == 'ar' or _arabic(orig)
    for v in (arabic + rest) if is_ar else (rest + arabic):
        if v and v not in out:
            out.append(v)
    return out


def english_name(tmdb_id, kind='tv'):
    """اسم TMDb الإنجليزي (اللي TMDb Helper نفسه بيلاقيه). '' لو مش متاح."""
    if not enabled() or not tmdb_id:
        return ''
    d = _get('%s/%s' % (kind, tmdb_id), '', lang='en')
    return (d.get('name' if kind == 'tv' else 'title') or d.get('original_name') or '').strip()


def details(tv_id, kind='tv'):
    """تصنيفات، استوديو/شبكة، وأبطال المسلسل. {} لو مفيش."""
    if not enabled() or not tv_id:
        return {}
    d = _get('%s/%s' % (kind, tv_id), '&append_to_response=credits')
    if not d:
        return {}
    studios = [n.get('name') for n in (d.get('networks') or [])] + \
              [c.get('name') for c in (d.get('production_companies') or [])]
    cast = [{'name': c.get('name', ''), 'role': c.get('character', ''), 'order': i,
             'thumb': (IMG + 'w185' + c['profile_path']) if c.get('profile_path') else ''}
            for i, c in enumerate((d.get('credits') or {}).get('cast') or []) if i < 12]
    return {'genre': [g.get('name') for g in (d.get('genres') or []) if g.get('name')],
            'studio': [x for x in studios if x][:3], 'cast': cast}


def year(tmdb_id, kind='movie'):
    """سنة العمل من TMDb (نص 4 أرقام) أو ''."""
    if not enabled() or not tmdb_id:
        return ''
    d = _get('%s/%s' % (kind, tmdb_id), '', lang='en')
    return (d.get('release_date') or d.get('first_air_date') or '')[:4]
