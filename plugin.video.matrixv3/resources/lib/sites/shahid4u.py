# -*- coding: utf-8 -*-
"""shahid4u.py - موقع Shahid4u (النطاق الافتراضي: shahed4u.here، بيحوّل لدومين تاني والموقع نفسه بيتبع).
Ported from MatrixV2 (sites/shahidu.py) and checked against live pages (Nov 27, 2026).
  - listing/search: <a href class="show-card"> .. <p class="title">; next: <a rel="next">
  - /film/.. = movie. /episode/.. and /season/.. = series (grouped by show name, like V2).
  - season/episode lists: <a class="epss" href> with the number in the last <span>.
  - servers: page -> <a class="btn download"> -> download page -> <a class="btn btn-down" href="/m/..">
    each /m/ link redirects to the real host: V2 opens it with the iOS user agent + Referer = the download page.
    NOT device-verified: the /m/ step answers only inside a real session (my server cannot replay it).
  - No Cloudflare solving: a refused request is logged and shown as a notice.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, unquote, urljoin, urlsplit

from resources.lib import hosters, http, icons, items, kodi, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'shahid4u'
DOMAIN = sitecfg.domain('shahid4u')
URL_MAIN = 'https://' + DOMAIN + '/'
# أقسام V2 من غير الأنمي: أفلام أجنبي/عربي، مسلسلات أجنبي/عربي، رمضان
SECTIONS = [  # كل أقسام الموقع الحية (من قايمته) ما عدا الأنمي والآسيوي
    (30157, 'category/%D8%A7%D9%81%D9%84%D8%A7%D9%85-%D8%A7%D8%AC%D9%86%D8%A8%D9%8A'),
    (30011, 'category/%D8%A7%D9%81%D9%84%D8%A7%D9%85-%D8%B9%D8%B1%D8%A8%D9%8A'),
    (30018, 'category/%D8%A7%D9%81%D9%84%D8%A7%D9%85-%D9%87%D9%86%D8%AF%D9%8A'),
    (30014, 'category/%D8%A7%D9%81%D9%84%D8%A7%D9%85-%D8%AA%D8%B1%D9%83%D9%8A%D8%A9'),
    (30162, 'category/%D9%85%D8%B3%D9%84%D8%B3%D9%84%D8%A7%D8%AA-%D8%A7%D8%AC%D9%86%D8%A8%D9%8A'),
    (30021, 'category/%D9%85%D8%B3%D9%84%D8%B3%D9%84%D8%A7%D8%AA-%D8%B9%D8%B1%D8%A8%D9%8A'),
    (30023, 'category/%D9%85%D8%B3%D9%84%D8%B3%D9%84%D8%A7%D8%AA-%D8%AA%D8%B1%D9%83%D9%8A%D8%A9'),
    (30026, 'category/%D9%85%D8%B3%D9%84%D8%B3%D9%84%D8%A7%D8%AA-%D9%85%D8%AF%D8%A8%D9%84%D8%AC%D8%A9'),
    (30028, 'category/%D9%85%D8%B3%D9%84%D8%B3%D9%84%D8%A7%D8%AA-%D9%87%D9%86%D8%AF%D9%8A%D8%A9'),
    (30032, 'category/%D9%85%D8%B3%D9%84%D8%B3%D9%84%D8%A7%D8%AA-%D8%B1%D9%85%D8%B6%D8%A7%D9%86-2026'),
    (30030, 'category/%D8%A8%D8%B1%D8%A7%D9%85%D8%AC-%D8%AA%D9%84%D9%81%D8%B2%D9%8A%D9%88%D9%86%D9%8A%D8%A9'),
    (30029, 'category/%D8%B9%D8%B1%D9%88%D8%B6-%D9%85%D8%B5%D8%A7%D8%B1%D8%B9%D8%A9'),
]
JUNK_WORDS = ('مشاهدة', 'مترجمة', 'مترجم', 'فيلم', 'مسلسل', 'اون لاين', 'أون لاين')
# نفس الـ UA بتاع V2 للخطوات دي (iOS)
Q = "%/:?=&!+$,;@#[]()*'~-._"


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    try:
        html = http.fetch(url, cookies=SITE, **kw)
    except http.FetchError as e:
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.log_error('shahid4u: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
            kodi.notify_error(kodi.t(30166))
        else:
            kodi.log_error('shahid4u: request failed (%s)' % e)
        return ''
    if 'Just a moment' in html[:3000]:
        kodi.log_error('shahid4u: Cloudflare challenge page (HTTP 200) for %s' % url)
        kodi.notify_error(kodi.t(30166))
        return ''
    return html


def _title(value):
    """يشيل السنة وكلام الموقع، ويقطع عند الموسم/الحلقة (زي V2)."""
    value = unescape(re.sub(r'\b(?:19|20)\d{2}\b', '', value))
    for w in JUNK_WORDS:
        value = value.replace(w, '')
    return re.sub(r'\s+', ' ', value.split('الموسم')[0].split('الحلقة')[0]).strip(' -:')


def _is_series(url):
    path = urlsplit(url).path
    return any(x in path for x in ('/serie/', '/series/', '/season/', '/episode/'))


def _parse_cards(html):
    """[(رابط، بوستر، عنوان كامل)] من show-card."""
    out = []
    for m in re.finditer(r'<a\s[^>]*?href="([^"]+)"[^>]*?class="show-card"[^>]*>(.*?)</a>', html, re.S):
        t = re.search(r'class="title"[^>]*>([^<]*)<', m.group(2))
        img = re.search(r'<img[^>]+?(?:data-src|src)="([^"]+)"', m.group(2))
        if t:
            out.append((urljoin(URL_MAIN, unescape(m.group(1))), img.group(1) if img else '', unescape(t.group(1)).strip()))
    return out


def _next_page(html, base):
    m = re.search(r'<a\s[^>]*?href="([^"]+)"[^>]*?rel="next"', html, re.S)
    if not m:
        return ''
    url = urljoin(base, unescape(m.group(1)))
    return url if urlsplit(url).netloc == urlsplit(base).netloc else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['sUrl'] = URL_MAIN + 'search?s=' + quote(text)
    listing(p)


def _rows(cards):
    rows, seen = [], set()
    for url, poster, full in cards:
        name = _title(full)
        series = _is_series(url)
        key = name.casefold() if series else url
        if not name or key in seen:
            continue
        seen.add(key)
        year = (re.search(r'\b((?:19|20)\d{2})\b', full) or [None, ''])[1]
        if series:
            rows.append(items.Item(name, _item_url('seasons', sUrl=url, sName=name, sThumbnail=poster, year=year, mt='tvshow'),
                                   poster=poster, year=year, mediatype='tvshow'))
        else:
            action, folder = playback.row_target()
            rows.append(items.Item(name, _item_url(action, sUrl=url, sName=name, sThumbnail=poster, year=year, mt='movie'),
                                   poster=poster, year=year, mediatype='movie', is_folder=folder))
    return rows


@route(SITE, 'list')
def listing(p):
    url = p.require('sUrl')
    html = _get(url, referer=URL_MAIN, cache_minutes=60)
    rows = _rows(_parse_cards(html))
    if not rows:
        if html:
            kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    meta.add_tmdb(rows)
    nxt = _next_page(html, url)
    if nxt:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


# ---------- المواسم والحلقات ----------

def _parts(html, base, kind):
    """[(رابط، رقم)] من a.epss اللي رابطها /season/ أو /episode/ (بدون تكرار)."""
    out, seen = [], set()
    for m in re.finditer(r'<a\s[^>]*?href="([^"]+)"[^>]*?class="epss[^"]*"[^>]*>(.*?)</a>', html, re.S):
        link = urljoin(base, unescape(m.group(1)))
        if '/%s/' % kind not in urlsplit(link).path or link in seen:
            continue
        spans = re.findall(r'<span[^>]*>([^<]*)</span>', m.group(2))
        num = re.search(r'\d+', (spans[-1] if spans else re.sub(r'<[^>]+>', '', m.group(2))).translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
        if num:
            seen.add(link)
            out.append((link, num.group(0)))
    return out


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    html = _get(sUrl, referer=URL_MAIN)
    found = _parts(html, sUrl, 'season')
    if not found:  # مفيش قايمة مواسم: الصفحة نفسها فيها الحلقات
        p._d['season'] = p.get('season', '1')
        episodes(p)
        return
    name, poster = p.get('sName', ''), p.get('sThumbnail', '')
    found.sort(key=lambda f: int(f[1]))
    rows = [items.Item('Season ' + n, _item_url('episodes', sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), season=n),
                       poster=poster, season=n, mediatype='season') for u, n in found]
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _fetch_episodes(sUrl):
    found = _parts(_get(sUrl, referer=URL_MAIN), sUrl, 'episode')
    found.sort(key=lambda f: int(f[1]))
    return found


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    found = _fetch_episodes(sUrl)
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(n, u) for u, n in found])
    upnext.remember_show(SITE, name, sUrl)
    rows = [items.Item('Episode ' + n, _item_url(action, sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=n),
                       poster=poster, season=season, episode=n, mediatype='episode', is_folder=folder) for u, n in found]
    if not rows:
        kodi.log_error('shahid4u episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _download_url(html, base):
    m = re.search(r'<a\s[^>]*?href="([^"]+)"[^>]*class="btn download"', html)
    return urljoin(base, unescape(m.group(1))) if m else ''


def _server_rows(html, base):
    """[(رابط /m/، اسم السيرفر، الجودة)] من صفحة التحميل (نفس pattern بتاع V2)."""
    out = []
    for link, name, quality in re.findall(
            r'<a\s[^>]*?href="([^"]+)"[^>]*class="btn btn-down\s*"[^>]*>\s*<div class="icon">\s*<i[^>]*></i>\s*</div>\s*<div class="info\s*">\s*'
            r'<span>([^<]+)</span>\s*<span>\s*<i[^>]*></i>\s*<span>(\d+)</span>', html):
        out.append((urljoin(base, unescape(link)), unescape(name).strip(), quality))
    return out


def _collect(p):
    """كل السيرفرات: ([(label, 'shmirror', 'رابط$$ريفرر')], mv). كل /m/ بيتفتح بـUA الموبايل والـReferer زي V2."""
    sUrl = p.require('sUrl')
    page = _get(sUrl, referer=URL_MAIN)
    mv = meta.carry(p, page=sUrl)
    dl = _download_url(page, sUrl)
    servers, seen = [], set()
    if dl:
        dpage = _get(dl, referer=URL_MAIN, mobile=True)
        site_hosts = {urlsplit(URL_MAIN).netloc.lower(), urlsplit(dl).netloc.lower()}  # الدومين الحالي + اللي الموقع حوّل له
        for link, name, quality in _server_rows(dpage, dl):
            final = http.final_url(link, referer=dl, mobile=True, cookies=SITE)
            host = urlsplit(final).netloc.lower().split(':')[0]
            if not final or not host or host in site_hosts or final in seen or hosters.is_blocked(final, name):
                continue
            seen.add(final)
            servers.append(('%s - %s' % (name, quality), 'shmirror', '%s$$%s' % (final, quote(dl, safe=Q))))  # Referer لازم ASCII
    servers = hosters.order(servers)
    if not servers:
        kodi.log_error('shahid4u hosts: no servers on %s' % sUrl)
        return None, mv
    kodi.log('shahid4u hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    url, _, referer = spec.partition('$$')
    kodi.log('shahid4u: mirror -> %s' % urlsplit(url).netloc)
    return resolve.resolve_stream(url, quiet=True) or (resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else '')


playback.STREAMERS['shmirror'] = _stream_mirror


@route(SITE, 'hosts')
def hosts(p):
    servers, mv = _collect(p)
    if not servers:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    full = meta.item_fields(meta.for_play(mv))
    items.directory([items.Item(label, _item_url('server', spec=link, **mv), is_folder=False, **full) for label, kind, link in servers], content='videos')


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
