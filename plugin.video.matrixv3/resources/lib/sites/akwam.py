# -*- coding: utf-8 -*-
"""akwam.py - موقع Akwam (النطاق الافتراضي: akwam.ss).
Ported from MatrixV2 (sites/akwam.py), re-checked on live pages (Nov 27, 2026).
  - listing: /movies?section=N, /series?section=N: <div class="entry-box"> (href class="box", data-src, alt, year badge); next: rel="next".
  - each season is its OWN series page (/series/ID/name-الموسم-الثاني): the list shows one row per show,
    "seasons" finds the other seasons by searching the show name.
  - episodes: links /episode/.. under the "الحلقات" header. Servers: the page's /watch/ link -> <source src size> (direct mp4).
  - search: /search?q=TEXT (same cards).
"""
import re
import sys
from html import unescape
from urllib.parse import quote, quote_plus, urljoin, urlsplit

from resources.lib import seasons as _seasons, hosters, http, icons, items, kodi, meta, params, playback, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'akwam'
DOMAIN = sitecfg.domain('akwam')
URL_MAIN = 'https://' + DOMAIN + '/'
# أقسام V2 (من غير الأطفال/الأنمي)
SECTIONS = [
    (30157, 'movies?section=30'),
    (30011, 'movies?section=29'),
    (30162, 'series?section=30'),
    (30021, 'series?section=29'),
    (30032, 'series?section=0&category=87'),
]
_norm, _season_num = _seasons.norm, _seasons.season_num


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _enc(url):
    """روابط أكوام فيها عربي: تتشفّر قبل الطلب."""
    return quote(url, safe=":/?=&%#@+,;~")


def _get(url, **kw):
    try:
        return http.fetch(_enc(url), cookies=SITE, **kw)
    except http.FetchError as e:
        kodi.log_error('akwam: request failed (%s) %s [%s]' % (url, e, e.detail))
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.notify_error(kodi.t(30166))
        return ''


def _show_name(alt):
    """اسم المسلسل بدون الموسم."""
    return re.sub(r'\s+', ' ', unescape(alt).split('الموسم')[0]).strip(' -:')


def _parse_cards(html):
    """[(رابط، بوستر، عنوان كامل، سنة)] من entry-box."""
    out = []
    for block in re.split(r'<div class="entry-box', html)[1:]:
        m = re.search(r'<a href="([^"]+)" class="box">.*?data-src="([^"]+)"[^>]*alt="([^"]*)"', block, re.S)
        if not m:
            continue
        year = re.search(r'badge-secondary[^>]*>\s*(\d{4})', block)
        out.append((urljoin(URL_MAIN, unescape(m.group(1))), unescape(m.group(2)), unescape(m.group(3)), year.group(1) if year else ''))
    return out


def _next_page(html):
    m = re.search(r'<a class="page-link" href="([^"]+)" rel="next"', html)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _rows(cards):
    rows, seen = [], set()
    for url, poster, alt, year in cards:
        series = '/series/' in url
        name = _show_name(alt) if series else unescape(alt).strip()
        key = (_norm(name), series)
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
    html = _get(URL_MAIN + 'search?q=' + quote(text), referer=URL_MAIN)
    rows = _rows(_parse_cards(html))
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    _show(rows)


# ---------- المواسم والحلقات ----------

def _search_all(name, pages=4):
    """نتايج البحث بالاسم (لحد pages صفحات) - مواسم المسلسل متفرقة على صفحات."""
    cards, url = [], URL_MAIN + 'search?q=' + quote(name)
    for _ in range(pages):
        html = _get(url, referer=URL_MAIN)
        cards += _parse_cards(html)
        url = _next_page(html)
        if not url:
            break
    return cards


def _seasons_of(name, own_url, cards):
    """[(رقم، رابط)] مواسم المسلسل: نتايج البحث اللي اسمها نفس الاسم + الصفحة نفسها."""
    found = {}
    for url, _, alt, _y in cards:
        if '/series/' in url and _norm(_show_name(alt)) == _norm(name):
            found.setdefault(_season_num(alt), url)
    own = own_url
    if own and own not in found.values():
        found.setdefault(_season_num(unquote_path(own)), own)
    return sorted(found.items())


def unquote_path(url):
    from urllib.parse import unquote
    return unquote(urlsplit(url).path).replace('-', ' ')


@route(SITE, 'seasons')
def seasons(p):
    sUrl, name = p.require('sUrl'), p.get('sName', '')
    poster = p.get('sThumbnail', '')
    found = _seasons_of(name, sUrl, _search_all(name))
    rows = [items.Item('Season %d' % n, _item_url('episodes', sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), season=str(n)),
                       poster=poster, season=str(n), mediatype='season') for n, u in found]
    if not rows:
        kodi.log_error('akwam seasons: none for %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _episodes_in(html):
    """[(رابط، رقم)] من تحت "الحلقات"، بدون تكرار، مرتبة."""
    start = html.find('>الحلقات</span>')
    block = html[start:html.find('widget-4 widget widget-style-1 more', start)] if start >= 0 else ''
    nums = {}
    for url, label in re.findall(r'<a href="([^"]+)" class="text-white">(.*?)</a>', block, re.S):
        m = re.search(r'حلقة\s*(\d+)', unescape(label))
        if m:
            nums.setdefault(m.group(1), urljoin(URL_MAIN, unescape(url)))
    return sorted(((u, n) for n, u in nums.items()), key=lambda f: int(f[1]))


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    found = _episodes_in(_get(sUrl, referer=URL_MAIN))
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(n, u) for u, n in found])
    rows = [items.Item('Episode ' + n, _item_url(action, sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=n),
                       poster=poster, season=season, episode=n, mediatype='episode', is_folder=folder) for u, n in found]
    if not rows:
        kodi.log_error('akwam episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _watch_links(html):
    """روابط /watch/ في صفحة الفيلم/الحلقة (بدون تكرار)."""
    out = []
    for u in re.findall(r'href="(http[^"]+/watch/[^"]+)"', html):
        u = unescape(u)
        if u not in out:
            out.append(u)
    return out


def _sources(html):
    """[(رابط mp4، جودة)] من <source src size>."""
    out = []
    for src, size in re.findall(r'<source\s+src="([^"]+)"[^>]*?size="(\d+)"', html, re.S):
        src = unescape(src)
        src = 'https:' + src if src.startswith('//') else src
        if src.startswith('http') and 'youtube' not in src:
            out.append((src, size))
    return out


def _collect(p):
    sUrl = p.require('sUrl')
    mv = meta.carry(p, page=sUrl)
    servers, seen = [], set()
    for watch in _watch_links(_get(sUrl, referer=URL_MAIN)):
        for src, size in _sources(_get(watch, referer=sUrl)):
            if src not in seen and not hosters.is_blocked(src):
                seen.add(src)
                suffix = '|Referer=%s&User-Agent=%s' % (quote_plus(URL_MAIN), quote_plus(http.UA))
                if urlsplit(src).netloc.lower().endswith('dl365s.com'):
                    suffix += '&verifypeer=false'  # سيرفر الملفات مبعتش الـintermediate cert (السلسلة ناقصة) فـlibcurl بيرفض
                    kodi.log('akwam: dl365s.com sends an incomplete certificate chain, playing with verifypeer=false')
                servers.append(('Akwam %sp' % size, 'akdirect', src + suffix))
    if not servers:
        kodi.log_error('akwam hosts: no servers on %s' % sUrl)
        return None, mv
    kodi.log('akwam hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


playback.STREAMERS['akdirect'] = lambda spec: spec.replace(' ', '%20')  # mp4 مباشر مع هيدرز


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
    stream = playback.STREAMERS[p.get('kind') or 'akdirect'](p.require('spec'))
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
