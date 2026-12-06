# -*- coding: utf-8 -*-
"""shooflive.py - موقع Shooflive (النطاق الافتراضي: shooflive.watch). New port, checked on live pages (Nov 27, 2026).
  - listing: <div class="block-post"> href/title/data-src; next: the "›" link. /movies/.. = فيلم, /series/.. = مسلسل.
  - a series page lists its episodes (title "الموسم N الحلقة M"): seasons are grouped from those titles.
  - search: /search/WORD (cards <a class="slv2-card" href title> + <img src>).
  - servers: the episode/movie page has <div class="watch"><iframe> (albaplayer); that page lists "aplr-link" servers (?serv=N),
    each one an iframe with the real hoster.
  - Asian / Indian / animation sections are not included.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

from resources.lib import hosters, http, icons, items, kodi, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'shooflive'
DOMAIN = sitecfg.domain('shooflive')
URL_MAIN = 'https://' + DOMAIN + '/'
SECTIONS = [
    (30157, 'foreign-movies/'),
    (30011, 'arabic-movies/'),
    (30014, 'turkish-movies/'),
    (30162, 'foreign-series/'),
    (30021, 'arabic-series/'),
    (30023, 'turkish-series/'),
    (30026, 'dubbed-series/'),
    (30032, 'ramadan-series-2026/'),
]
JUNK = ('مترجمة', 'مترجم', 'مدبلج', 'فيلم', 'مسلسل', ' HD', 'كامل', 'اون لاين', 'اونلاين')
CARD = r'class="block-post">.+?href="([^"]+)"\s+title="([^"]+)".+?data-src=(?:"([^"]+)"|([^"\s]+))'


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    try:
        return http.fetch(url, cookies=SITE, **kw)
    except http.FetchError as e:
        kodi.log_error('shooflive: request failed (%s) %s [%s]' % (url, e, e.detail))
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.notify_error(kodi.t(30166))
        return ''


def _clean_title(name):
    name = unescape(name)
    name = name.split('الموسم')[0].split('الحلقة')[0].split('حلقة')[0]
    for w in JUNK:
        name = name.replace(w, '')
    year = ''
    m = re.search(r'(?<!^)(?<!\d)((?:19|20)\d{2})\b', name)
    if m:
        year = m.group(1)
        name = name.replace(year, '')
    return re.sub(r'\s+', ' ', name).strip(' -:'), year


def _parse_cards(html):
    """[(رابط، بوستر، عنوان)] من block-post."""
    return [(urljoin(URL_MAIN, unescape(u)), urljoin(URL_MAIN, unescape(a or b)), unescape(t)) for u, t, a, b in re.findall(CARD, html, re.S)]


def _search_cards(html):
    return [(urljoin(URL_MAIN, unescape(u)), urljoin(URL_MAIN, unescape(img)), unescape(t)) for u, t, img in
            re.findall(r'<a class="slv2-card" href="([^"]+)" title="([^"]*)".*?<img[^>]*?src="([^"]+)"', html, re.S)]


def _next_page(html):
    m = re.search(r"<a href='([^']+)'>&rsaquo;</a>", html) or re.search(r"class='current'>.+?</span><a href='([^']+)'", html, re.S)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _rows(cards):
    rows, seen = [], set()
    for url, poster, full in cards:
        if '/movies/' in url:
            series = False
        elif '/series/' in url:
            series = True
        else:
            continue  # الحلقات المنفردة مش بتتعرض كـ"مسلسل"
        name, year = _clean_title(full)
        key = (re.sub(r'[\W_]+', '', name.casefold()), series)
        if not name or key in seen:
            continue
        seen.add(key)
        if series:
            rows.append(items.Item(name, _item_url('seasons', sUrl=url, sName=name, sThumbnail=poster, year=year, mt='tvshow'),
                                   poster=poster, year=year, mediatype='tvshow'))
        else:
            action, folder = playback.row_target()
            rows.append(items.Item(name, _item_url(action, sUrl=url, sName=name, sThumbnail=poster, year=year, mt='movie'),
                                   poster=poster, year=year, mediatype='movie', is_folder=folder))
    return rows


def _show(rows, nxt=''):
    meta.add_tmdb(rows)
    if nxt:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


@route(SITE, 'list')
def listing(p):
    html = _get(p.require('sUrl'), referer=URL_MAIN, cache_minutes=60)
    rows = _rows(_parse_cards(html))
    if not rows:
        if html:
            kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    _show(rows, _next_page(html))


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    rows = _rows(_search_cards(_get(URL_MAIN + 'search/' + quote(text), referer=URL_MAIN)))
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    _show(rows)


# ---------- المواسم والحلقات ----------

def _episodes_all(html):
    """[(رابط، موسم، حلقة)] من صفحة المسلسل. الموسم من العنوان (مفيش = 1)."""
    out, seen = [], set()
    for url, poster, title in _parse_cards(html):
        if '/episode/' not in url or url in seen:
            continue
        seen.add(url)
        ep = re.search(r'الحلقة\s*(\d+)', title) or re.search(r'حلقة\s*(\d+)', title)
        se = re.search(r'الموسم\s*(\d+)', title)
        if ep:
            out.append((url, se.group(1) if se else '1', ep.group(1)))
    return out


@route(SITE, 'seasons')
def seasons(p):
    sUrl, name, poster = p.require('sUrl'), p.get('sName', ''), p.get('sThumbnail', '')
    nums = sorted({int(s) for _, s, _e in _episodes_all(_get(sUrl, referer=URL_MAIN))})
    if not nums:
        kodi.log_error('shooflive seasons: no episodes on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    rows = [items.Item('Season %d' % n, _item_url('episodes', sUrl=sUrl, sName=name, sThumbnail=poster, year=p.get('year', ''), season=str(n)),
                       poster=poster, season=str(n), mediatype='season') for n in nums]
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _episodes_in(html, season):
    nums = {}
    for url, s, e in _episodes_all(html):
        if s == season:
            nums.setdefault(e, url)
    return sorted(((u, n) for n, u in nums.items()), key=lambda f: int(f[1]))


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    found = _episodes_in(_get(sUrl, referer=URL_MAIN), season)
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(n, u) for u, n in found])
    rows = [items.Item('Episode ' + n, _item_url(action, sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=n),
                       poster=poster, season=season, episode=n, mediatype='episode', is_folder=folder) for u, n in found]
    if not rows:
        kodi.log_error('shooflive episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _player_url(html):
    m = re.search(r'<div class="watch">.+?src="([^"]+)"', html, re.S)
    return unescape(m.group(1)) if m else ''


def _server_links(html):
    """[(اسم، رابط)] من أزرار aplr-link."""
    return [(unescape(n).strip(), unescape(u)) for u, n in re.findall(r'class="aplr-link[^"]*" href="([^"]+)" role="button">\s*([^<>\s][^<]*)\s*</a>', html)]


def _iframes(html):
    out = []
    for e in re.findall(r'<iframe[^>]*?src="([^"]+)"', html):
        e = unescape(e)
        e = 'https:' + e if e.startswith('//') else e
        if e.startswith('http') and 'youtube' not in e:
            out.append(e)
    return out


def _host_name(url):
    parts = urlsplit(url).netloc.split('.')
    return parts[-2] if len(parts) >= 2 else urlsplit(url).netloc


def _collect(p):
    sUrl = p.require('sUrl')
    mv = meta.carry(p, page=sUrl)
    servers, seen = [], set()
    player = _player_url(_get(sUrl, referer=URL_MAIN))
    page = _get(player, referer=sUrl) if player else ''
    buttons = _server_links(page)
    pages = [(buttons[0][0] if buttons else '', page)] + [(n, _get(u, referer=sUrl)) for n, u in buttons[1:]]
    for name, html in pages:
        for e in _iframes(html):
            if e not in seen and not hosters.is_blocked(e) and urlsplit(e).netloc != urlsplit(player).netloc:
                seen.add(e)
                servers.append((name or _host_name(e), 'shflmirror', '%s$$%s' % (e, urljoin(player, '/'))))
    if not servers:
        kodi.log_error('shooflive hosts: no servers on %s' % sUrl)
        return None, mv
    kodi.log('shooflive hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    url, _, referer = spec.partition('$$')
    kodi.log('shooflive: mirror -> %s' % urlsplit(url).netloc)
    return resolve.resolve_stream(url, quiet=True) or (resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else '')


playback.STREAMERS['shflmirror'] = _stream_mirror


@route(SITE, 'hosts')
def hosts(p):
    servers, mv = _collect(p)
    if not servers:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    full = meta.item_fields(meta.for_play(mv))
    items.directory([items.Item(label, _item_url('server', spec=link, kind='shflmirror', **mv), is_folder=False, **full) for label, _k, link in servers], content='videos')


@route(SITE, 'server')
def server(p):
    stream = _stream_mirror(p.require('spec'))
    if not stream:
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.start(stream, p)


@route(SITE, 'pick')
def pick(p):
    servers, mv = _collect(p)
    if not servers:
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play([(l, 'shflmirror', u) for l, _k, u in servers], dict(mv, site=SITE), p.get('mode') or playback.mode())
