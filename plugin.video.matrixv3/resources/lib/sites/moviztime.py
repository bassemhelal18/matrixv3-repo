# -*- coding: utf-8 -*-
"""moviztime.py - موقع Moviztime / وقت الأفلام (النطاق الافتراضي: moviztime.site). New port, checked on live pages (Nov 27, 2026).
  - listing: <p class="thumb"> href/title/src; next: <link rel="next">. فيلم = صفحة عادية، مسلسل = /series/.. (كل موسم صفحة لوحده).
  - مسلسل: القايمة بتدمج مواسم نفس المسلسل في صف واحد، والمواسم بتتلاقي بالبحث باسم المسلسل (seasons.py).
  - صفحة الموسم: بلوكات سيرفرات <div class="title">، فيها أزرار الحلقات (onclick ... iframe_area.location.href='URL').
  - الفيلم: data-src (مشغّل vidhls، محتاج Referer الموقع). صفحة التحميل فيها lockers بس (مش بتتعرض).
  - Asian / Indian / animation sections are not included.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

from resources.lib import seasons as _seasons, hosters, http, icons, items, kodi, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'moviztime'
DOMAIN = sitecfg.domain('moviztime')
URL_MAIN = 'https://' + DOMAIN + '/'
SECTIONS = [
    (30157, 'category/%d8%a3%d9%81%d9%84%d8%a7%d9%85-%d8%a3%d8%ac%d9%86%d8%a8%d9%8a%d8%a9/'),
    (30014, 'category/%d8%a3%d9%81%d9%84%d8%a7%d9%85-%d8%aa%d8%b1%d9%83%d9%8a%d8%a9/'),
    (30162, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a3%d8%ac%d9%86%d8%a8%d9%8a%d8%a9-%d9%85%d8%aa%d8%b1%d8%ac%d9%85%d8%a9-e/'),
]
JUNK = ('مترجمة', 'مترجم', 'مدبلج', 'فيلم', 'مسلسل', ' HD', 'كامل', 'اون لاين', 'اونلاين')
CARD = r'<p class="thumb">.+?href="([^"]+)" title="([^"]+)">.+?src="([^"]+)'


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    try:
        return http.fetch(url, cookies=SITE, **kw)
    except http.FetchError as e:
        kodi.log_error('moviztime: request failed (%s) %s [%s]' % (url, e, e.detail))
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.notify_error(kodi.t(30166))
        return ''


def _clean_title(name):
    name = unescape(name).split('الموسم')[0].split('الحلقة')[0]
    for w in JUNK:
        name = name.replace(w, '')
    year = ''
    m = re.search(r'(?<!^)(?<!\d)((?:19|20)\d{2})\b', name)
    if m:
        year = m.group(1)
        name = name.replace(year, '')
    return re.sub(r'\s+', ' ', name).strip(' -:'), year


def _parse_cards(html):
    """[(رابط، بوستر، عنوان)]."""
    return [(urljoin(URL_MAIN, unescape(u)), urljoin(URL_MAIN, unescape(img)), unescape(t)) for u, t, img in re.findall(CARD, html, re.S)]


def _next_page(html):
    m = re.search(r'<link rel="next" href="([^"]+)', html)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _rows(cards):
    rows, seen = [], set()
    for url, poster, full in cards:
        series = '/series/' in url
        name, year = _clean_title(full)
        key = (_seasons.norm(name), series)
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


def _search_all(text, pages=3):
    cards, url = [], URL_MAIN + '?s=' + quote(text)
    for _ in range(pages):
        html = _get(url, referer=URL_MAIN)
        cards += _parse_cards(html)
        url = _next_page(html)
        if not url:
            break
    return cards


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    rows = _rows(_search_all(text, 1))
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    _show(rows)


# ---------- المواسم والحلقات ----------

def _seasons_of(name, own_url, cards):
    """[(رقم، رابط)]: صفحات المسلسل بنفس الاسم (كل موسم صفحة) + الصفحة نفسها."""
    found = {}
    for url, _, full in cards:
        if '/series/' in url and _seasons.norm(_clean_title(full)[0]) == _seasons.norm(name):
            found.setdefault(_seasons.season_num(full), url)
    if own_url and own_url not in found.values():
        from urllib.parse import unquote
        found.setdefault(_seasons.season_num(unquote(own_url).replace('-', ' ').replace('/', ' ')), own_url)
    return sorted(found.items())


@route(SITE, 'seasons')
def seasons(p):
    sUrl, name, poster = p.require('sUrl'), p.get('sName', ''), p.get('sThumbnail', '')
    found = _seasons_of(name, sUrl, _search_all(name))
    rows = [items.Item('Season %d' % n, _item_url('episodes', sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), season=str(n)),
                       poster=poster, season=str(n), mediatype='season') for n, u in found]
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _server_blocks(html):
    """[(اسم السيرفر، [(رابط، رقم الحلقة)])] من صفحة الموسم."""
    out = []
    for title, block in re.findall(r'<div class="title">(.+?)</div>(.+?)</div>', html, re.S):
        eps = []
        for url, label in re.findall(r"onclick=.+?\.href='([^']+)'.+?>(.+?)</button>", block, re.S):
            m = re.search(r'\d+', re.sub(r'<[^>]+>', '', unescape(label)))
            if m:
                eps.append((unescape(url), m.group(0)))
        if eps:
            out.append((re.sub(r'<[^>]+>', '', unescape(title)).strip(), eps))
    return out


def _episodes_in(html):
    nums = sorted({int(n) for _t, eps in _server_blocks(html) for _u, n in eps})
    return nums


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    nums = _episodes_in(_get(sUrl, referer=URL_MAIN))
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(str(n), sUrl) for n in nums])
    rows = [items.Item('Episode %d' % n, _item_url(action, sUrl=sUrl, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=str(n)),
                       poster=poster, season=season, episode=str(n), mediatype='episode', is_folder=folder) for n in nums]
    if not rows:
        kodi.log_error('moviztime episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _movie_players(html):
    out = []
    for u in re.findall(r'data-src="([^"]+)', html):
        u = unescape(u)
        u = 'https:' + u if u.startswith('//') else u
        if u.startswith('http') and 'youtube' not in u and u not in out:
            out.append(u)
    return out


def _host_name(url):
    parts = urlsplit(url).netloc.split('.')
    return parts[-2] if len(parts) >= 2 else urlsplit(url).netloc


def _collect(p):
    sUrl = p.require('sUrl')
    mv = meta.carry(p, page=sUrl)
    html = _get(sUrl, referer=URL_MAIN)
    ep = p.get('episode')
    links = []
    if ep and p.get('mt') == 'episode':
        for server, eps in _server_blocks(html):
            links += [(server, u) for u, n in eps if int(n) == int(ep)]
    else:
        links = [(_host_name(u), u) for u in _movie_players(html)]
    servers, seen = [], set()
    for label, url in links:
        if url not in seen and not hosters.is_blocked(url):
            seen.add(url)
            servers.append((label, 'mtmirror', '%s$$%s' % (url, URL_MAIN)))
    if not servers:
        kodi.log_error('moviztime hosts: no servers on %s' % sUrl)
        return None, mv
    kodi.log('moviztime hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    url, _, referer = spec.partition('$$')
    kodi.log('moviztime: mirror -> %s' % urlsplit(url).netloc)
    return resolve.resolve_stream(url, quiet=True) or (resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else '')


playback.STREAMERS['mtmirror'] = _stream_mirror


@route(SITE, 'hosts')
def hosts(p):
    servers, mv = _collect(p)
    if not servers:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    full = meta.item_fields(meta.for_play(mv))
    items.directory([items.Item(label, _item_url('server', spec=link, kind=kind, **mv), is_folder=False, **full) for label, kind, link in servers], content='videos')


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
    playback.pick_and_play(servers, dict(mv, site=SITE), p.get('mode') or playback.mode())
