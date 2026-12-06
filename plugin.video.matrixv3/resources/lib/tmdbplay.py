# -*- coding: utf-8 -*-
"""tmdbplay.py - تشغيل من TMDb Helper على أي موقع (أفلام).
TMDb Helper player entry for every site, not only ArabSeed. Flow for a movie:
TMDb id -> names + year -> the site's own `search` route (captured like global search) ->
the row whose title matches -> the site's own `pick` route (auto mode) plays it.
site=auto tries every enabled site in menu order and plays the first that works.
Series: ArabSeed keeps its own route; the other sites walk their own seasons/episodes routes (captured, not drawn).
"""
import re
from urllib.parse import parse_qsl, urlsplit

from resources.lib import globalsearch, items, kodi, params, playback, router, sitecfg, titles, tmdb, upnext

AUTO = 'auto'


_TASHKEEL = re.compile('[\u064B-\u065F\u0670\u0640]')
_AR_MAP = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا', 'ى': 'ي', 'ئ': 'ي', 'ة': 'ه', 'ؤ': 'و'})


def arnorm(text):
    """عربي موحّد: من غير تشكيل/تطويل، وألف/ياء/تاء مربوطة بشكل واحد."""
    return _TASHKEEL.sub('', text or '').translate(_AR_MAP)


def _norm(text):
    return re.sub(r'[\W_]+', '', arnorm(titles.clean(text or ''))).casefold()


def _keys(text):
    """مفاتيح المقارنة: الاسم، والاسم من غير سنة في الآخر (Cloud Atlas 2012 == Cloud Atlas)."""
    bare = re.sub(r'\s*\(?(?:19|20)\d{2}\)?\s*$', '', titles.clean(text or ''))
    return {k for k in (_norm(text), _norm(bare)) if k}


def search_terms(names):
    """كلمات البحث: كل الأسماء الأول (عربي/إنجليزي/أصلي)، وبعدين نسخ من غير apostrophe وعلامات -> مسافة."""
    out = [n for n in dict.fromkeys(names) if n]
    for n in names:
        plain = re.sub(r"['\u2019\u2018`]", '', n)
        spaced = re.sub(r'[^\w]+', ' ', n).strip()
        for v in (plain, spaced):
            if v and v not in out:
                out.append(v)
    return out


def pick_row(rows, names, year='', kind='movie'):
    """أحسن صف (فيلم أو مسلسل): اسمه بيساوي أي اسم من TMDb، والسنة (لو معروفة) بتفرق سنة واحدة بالكتير."""
    wanted = {k for n in names for k in _keys(n)}
    best = None
    for r in rows:
        if r.mediatype != kind or not (_keys(r.title) & wanted):
            continue
        ry = str(r.year or '')
        if year and ry.isdigit() and abs(int(ry) - int(year)) > 1:
            continue
        if year and ry == year:
            return r  # نفس السنة بالظبط: ده هو
        best = best or r
    return best


def _find(sites, names, year, kind='movie'):
    """{site_id: row} للمواقع اللي لقت الفيلم. بيجرّب كلمات البحث واحدة واحدة للمواقع اللي لسه."""
    found = {}
    for term in search_terms(names)[:7]:
        todo = [s for s in sites if s['id'] not in found]
        if not todo:
            break
        for s, rows in globalsearch.search_all(term, todo):
            hit = pick_row(rows, names, year, kind)
            if hit:
                found[s['id']] = hit
    return found


def _how(auto=False):
    """Auto (كل المواقع) دايماً auto: مفيش قايمة ولا نافذة اختيار لكل موقع. الموقع الواحد: اختيارك (list -> auto)."""
    return 'auto' if auto or playback.mode() == 'list' else playback.mode()


def _call_pick(site_id, row, auto=False, tmdb_id=''):
    q = dict(parse_qsl(urlsplit(row.url).query))
    q.update(site=site_id, action='pick', mt='movie', mode=_how(auto))
    if tmdb_id:
        q['tmdb_id'] = str(tmdb_id)
    router.ROUTES[(site_id, 'pick')](params.Params(params.build_url('', **q)))


def _try_quiet(action):
    """يشغّل action() من غير ما يبلّغ Kodi بالفشل. True لو اتسلّم رابط."""
    state = {'ok': False}
    o_start, o_fail, o_note = playback.start, items.fail_resolved, kodi.notify_error

    def start(*a, **k):
        state['ok'] = True
        return o_start(*a, **k)

    playback.start, items.fail_resolved, kodi.notify_error = start, (lambda: None), (lambda *a, **k: None)
    try:
        action()
    except Exception as e:
        kodi.log_error('tmdbplay auto: failed: %s' % str(e)[:120])
    finally:
        playback.start, items.fail_resolved, kodi.notify_error = o_start, o_fail, o_note
    return state['ok']


def _fail(msg_id):
    kodi.notify_error(kodi.t(msg_id))
    items.fail_resolved()


# ---------- المسلسلات: نمشي على مسارات الموقع (مواسم -> حلقات) من غير ما نرسم حاجة ----------

def _query_of(row):
    return dict(parse_qsl(urlsplit(row.url).query))


def _capture(site_id, q):
    """يشغّل مسار الموقع (seasons / episodes) ويمسك الصفوف بدل ما يرسمها."""
    globalsearch._install()
    rows, tl = [], globalsearch._tl
    tl.cap, tl.text = rows, ''
    try:
        fn = router.ROUTES.get((site_id, q.get('action', '')))
        if fn:
            fn(params.Params(params.build_url('', **q)))
    except Exception as e:
        kodi.log_error('tmdbplay %s: %s failed: %s' % (site_id, q.get('action'), str(e)[:120]))
    finally:
        tl.cap = None
    return rows


def _num(value):
    v = str(value or '').strip()
    return int(v) if v.isdigit() else None


def episode_query(site_id, show_row, season, episode):
    """باراميترات صف الحلقة المطلوبة (موسم/حلقة من TMDb) من صف المسلسل، أو None لو الموقع معندوش."""
    q = _query_of(show_row)
    for _ in range(3):  # مسلسل -> موسم -> حلقات (أو حلقات على طول)
        rows = _capture(site_id, q)
        for r in rows:
            if r.mediatype == 'episode' and _num(r.episode) == _num(episode) and _num(r.season) in (None, _num(season)):
                return _query_of(r)
        seasons = [r for r in rows if r.mediatype == 'season' and _num(r.season) == _num(season)]
        if not seasons:
            return None
        q = _query_of(seasons[0])
    return None


def _call_pick_episode(site_id, q, season, episode, tmdb_id, auto=False):
    q = dict(q)
    q.update(site=site_id, action='pick', mt='episode', season=str(season), episode=str(episode), mode=_how(auto), tmdb_id=str(tmdb_id))
    if q.get('sName'):
        upnext.remember_tmdb(site_id, q['sName'], tmdb_id)
    router.ROUTES[(site_id, 'pick')](params.Params(params.build_url('', **q)))


def _run_tv(site_id, p):
    tid = p.require('tmdb_id')
    season, episode = p.get('season', '1'), p.get('episode', '1')
    names = tmdb.names(tid, 'tv')
    if not names:
        kodi.log_error('tmdbplay: no TMDb names for tv %s' % tid)
        _fail(30231)
        return
    own = router.ROUTES.get(('arabseed', 'tmdbplay_own'))
    if site_id != AUTO:
        s = sitecfg.BY_ID.get(site_id)
        hit = _find([s], names, '', 'tvshow').get(site_id) if s else None
        q = episode_query(site_id, hit, season, episode) if hit else None
        if not q:
            kodi.log_error('tmdbplay %s: no S%sE%s for %s' % (site_id, season, episode, names))
            _fail(30231 if not hit else 30053)
            return
        _call_pick_episode(site_id, q, season, episode, tid)
        return
    found = _find(sitecfg.enabled_sites(), names, '', 'tvshow')
    for s in sitecfg.enabled_sites():
        row = found.get(s['id'])
        if not row:
            continue
        kodi.log('tmdbplay auto: trying %s (S%sE%s)' % (s['id'], season, episode))
        if s['id'] == 'arabseed' and own:
            pp = params.Params(params.build_url('', **dict(p.as_dict(), mode='auto')))
            if _try_quiet(lambda: own(pp)):
                return
            continue
        q = episode_query(s['id'], row, season, episode)
        if q and _try_quiet(lambda: _call_pick_episode(s['id'], q, season, episode, tid, auto=True)):
            return
    kodi.log_error('tmdbplay auto: nothing playable for %s S%sE%s, matches on: %s' % (names, season, episode, ','.join(found) or 'none'))
    _fail(30231)


def run(site_id, p):
    own = router.ROUTES.get(('arabseed', 'tmdbplay_own'))
    if site_id == 'arabseed' and own:  # ArabSeed ليه طريقه الخاص (أفلام ومسلسلات)
        own(p)
        return
    if p.get('type', 'movie') == 'tv':
        _run_tv(site_id, p)
        return
    tid = p.require('tmdb_id')
    names = tmdb.names(tid, 'movie')
    year = tmdb.year(tid, 'movie')
    if not names:
        kodi.log_error('tmdbplay: no TMDb names for %s' % tid)
        _fail(30231)
        return
    if site_id != AUTO:
        s = sitecfg.BY_ID.get(site_id)
        hit = _find([s], names, year).get(site_id) if s else None
        if not hit:
            kodi.log_error('tmdbplay %s: no match for %s (%s)' % (site_id, names, year))
            _fail(30231)
            return
        _call_pick(site_id, hit, tmdb_id=tid)
        return
    found = _find(sitecfg.enabled_sites(), names, year)
    for s in sitecfg.enabled_sites():
        row = found.get(s['id'])
        if row:
            kodi.log('tmdbplay auto: trying %s' % s['id'])
            if _try_quiet(lambda: _call_pick(s['id'], row, auto=True, tmdb_id=tid)):
                return
    kodi.log_error('tmdbplay auto: nothing playable for %s (%s), matches on: %s' % (names, year, ','.join(found) or 'none'))
    _fail(30231)


def _register():
    arabseed_tv = router.ROUTES.get(('arabseed', 'tmdbplay'))
    if arabseed_tv:
        router.ROUTES[('arabseed', 'tmdbplay_own')] = arabseed_tv  # الأصلي (مسلسلات + أفلام ArabSeed)

    def make(site_id):
        return lambda p: run(site_id, p)
    for sid in [s['id'] for s in sitecfg.SITES] + [AUTO]:
        router.ROUTES[(sid, 'tmdbplay')] = make(sid)


_register()
