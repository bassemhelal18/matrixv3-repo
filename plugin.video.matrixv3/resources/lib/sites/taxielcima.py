# -*- coding: utf-8 -*-
"""taxielcima.py - موقع TaxiElCima / تاكسي السيما (النطاق الافتراضي: 1xb.txcima.com، بيتغير). New port, checked on live pages (Nov 27, 2026).
  - listing: <div class="SMallBloca"> href/title/img. فيلم = "مشاهدة فيلم"، المسلسل بيظهر كروت حلقات: بندمجها في صف واحد للمسلسل.
  - المسلسل: صفحة الحلقة فيها قايمة المواسم (class="Seasons")، وصفحة الموسم (/series/..) فيها حلقاته.
  - السيرفرات: <li data-url> في صفحة الحلقة/الفيلم + "watch/".
  - Asian / Indian / animation / Kuwaiti sections are not included.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, unquote, urljoin, urlsplit

from resources.lib import seasons as _seasons, hosters, http, icons, items, kodi, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'taxielcima'
DOMAIN = sitecfg.domain('taxielcima')
URL_MAIN = 'https://' + DOMAIN + '/'
SECTIONS = [
    (30157, '%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a/'),
    (30011, '%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%b9%d8%b1%d8%a8%d9%8a/'),
    (30014, '%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%aa%d8%b1%d9%83%d9%8a/'),
    (30162, '%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a%d8%a9/'),
    (30021, '%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%b9%d8%b1%d8%a8%d9%8a/'),
    (30023, '%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%aa%d8%b1%d9%83%d9%8a/'),
]
JUNK = ('مشاهدة', 'مترجمة', 'مترجم', 'مدبلجة', 'مدبلج', 'فيلم', 'مسلسل', ' HD', 'كامل', 'اون لاين', 'اونلاين')

def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    try:
        return http.fetch(url, cookies=SITE, **kw)
    except http.FetchError as e:
        kodi.log_error('taxielcima: request failed (%s) %s [%s]' % (url, e, e.detail))
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.notify_error(kodi.t(30166))
        return ''


def _clean_title(name):
    name = unescape(name).split('الموسم')[0].split('الحلقة')[0].strip()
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
    out = []
    for block in re.split(r'class="?SMallBloca"?', html)[1:]:
        m = re.search(r'<a href="([^"]+)" title="([^"]+)"', block)
        img = re.search(r'(?:<img src|data-image)="?([^"\s>]+)', block)
        if m:
            out.append((urljoin(URL_MAIN, unescape(m.group(1))), urljoin(URL_MAIN, unescape(img.group(1))) if img else '', unescape(m.group(2))))
    return out


def _next_page(html):
    m = re.search(r'<link rel="next" href="([^"]+)', html)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _is_episode(full):
    return 'الحلقة' in full and 'فيلم' not in full


def _rows(cards):
    rows, seen = [], set()
    for url, poster, full in cards:
        series = _is_episode(full)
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

def _season_links(html):
    """[(رقم الموسم، رابط صفحة الموسم)] من قايمة المواسم في صفحة الحلقة."""
    out = {}
    for url, title in re.findall(r'class="Hoverable" href="([^"]+)" title="([^"]+)"', html):
        if '/series/' not in url:
            continue
        out.setdefault(_seasons.season_num(unescape(title)), urljoin(URL_MAIN, unescape(url)))
    return sorted(out.items())


@route(SITE, 'seasons')
def seasons(p):
    sUrl, name, poster = p.require('sUrl'), p.get('sName', ''), p.get('sThumbnail', '')
    found = _season_links(_get(sUrl, referer=URL_MAIN, cache_minutes=60))
    if not found:  # مفيش قايمة: الصفحة نفسها موسمها
        found = [(_seasons.season_num(unquote(sUrl).replace('-', ' ')), sUrl)]
    rows = [items.Item('Season %d' % n, _item_url('episodes', sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), season=str(n)),
                       poster=poster, season=str(n), mediatype='season') for n, u in found]
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _season_episodes(html):
    """[(رقم الحلقة، رابط)] لحلقات الصفحة نفسها بس (باقي الكروت مسلسلات تانية)."""
    m = re.search(r'<title>(.*?)</title>', html, re.S)
    if not m:
        return []
    page = unescape(m.group(1)).split('الحلقة')[0]
    key, snum = _seasons.norm(page.split('الموسم')[0]), _seasons.season_num(page)
    eps = {}
    for url, full in re.findall(r'<a [^>]*href="([^"]+)"[^>]*title="([^"]*)"', html):
        url, full = urljoin(URL_MAIN, unescape(url)), unescape(full)
        if 'كامل' in full or 'الحلقة' not in full:
            continue
        if _seasons.norm(full.split('الموسم')[0].split('الحلقة')[0]) != key or _seasons.season_num(full.split('الحلقة')[0]) != snum:
            continue
        n = re.search(r'الحلقة\s*(\d+)', full)
        if n:
            eps.setdefault(int(n.group(1)), url)
    return sorted(eps.items())


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    eps = _season_episodes(_get(sUrl, referer=URL_MAIN))
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(str(n), u) for n, u in eps])
    rows = [items.Item('Episode %d' % n, _item_url(action, sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=str(n)),
                       poster=poster, season=season, episode=str(n), mediatype='episode', is_folder=folder) for n, u in eps]
    if not rows:
        kodi.log_error('taxielcima episodes: 0 found on %s' % sUrl)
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
    for u in re.findall(r'data-url="?([^"\s>]+)', html):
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
    html = _get(sUrl.rstrip('/') + '/watch/', referer=URL_MAIN)
    links = [(_host_name(u), u) for u in _movie_players(html)]
    servers, seen = [], set()
    for label, url in links:
        if url not in seen and not hosters.is_blocked(url):
            seen.add(url)
            servers.append((label, 'txmirror', '%s$$%s' % (url, URL_MAIN)))
    if not servers:
        kodi.log_error('taxielcima hosts: no servers on %s' % sUrl)
        return None, mv
    kodi.log('taxielcima hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    url, _, referer = spec.partition('$$')
    kodi.log('taxielcima: mirror -> %s' % urlsplit(url).netloc)
    return resolve.resolve_stream(url, quiet=True) or (resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else '')


playback.STREAMERS['txmirror'] = _stream_mirror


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
