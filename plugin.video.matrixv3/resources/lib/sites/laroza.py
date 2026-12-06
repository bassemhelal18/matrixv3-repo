# -*- coding: utf-8 -*-
"""laroza.py - موقع لاروزا (النطاق الافتراضي: laroza1.mom، النطاق بيتغير فبقى إعداد).
Written from live pages (Nov 28, 2026). NOT device-verified.
  - sections: category.php?cat=<slug>. Some slugs redirect with a META refresh (arabic-movies -> arabic-movies31):
    _get follows it; a numbered slug that stops answering is retried without its number.
  - every card is ONE video page (episodes too). Series cards are grouped by show name (text before "الحلقة"),
    so a show is one row; its season tabs + episode lists are on every episode page (SeasonsBox, data-serie=N).
  - servers: the video page links play.php?vid=ID (needs the video page as Referer) -> data-embed-url list.
    The embed hosts (okhd.site, film77.xyz) answered a Cloudflare challenge to my server: unverified on a device.
  - search: search.php?keywords=<text>&page=N. Pages: pagination <li class="active"> then page=N+1.
  - No Cloudflare solving: a refused request is logged and shown as a notice. No anime section.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

from resources.lib import hosters, http, icons, items, kodi, meta, params, playback, resume, router, sitecfg, upnext

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'laroza'
DOMAIN = sitecfg.domain('laroza')
URL_MAIN = 'https://' + DOMAIN + '/'
# (اسم القسم في strings.po، slug الموقع). من غير الأنمي.
SECTIONS = [
    (30011, 'arabic-movies'),
    (30157, 'all_movies_13'),
    (30018, 'indian-movies9'),
    (30021, 'arabic-series'),
    (30023, 'turkish-3isk-seriess'),
    (30162, 'english-series10'),
    (30028, '11indian-series'),
    (30032, 'ramadan-2026'),
    (30030, 'tv-programs12'),
]
Q = "%/:?=&!+$,;@#[]()*'~-._"
JUNK = ('مشاهدة', 'مشاهده', 'مترجمة', 'مترجم', 'اون لاين', 'أون لاين', 'كامل', 'كاملة', 'HD')


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    """يحمّل صفحة ويتبع META refresh (لحد 4). '' لو فشل (واللوج بيقول السبب)."""
    for _ in range(5):
        try:
            html = http.fetch(url, cookies=SITE, **kw)
        except http.FetchError as e:
            if e.reason in ('HTTP 403', 'HTTP 503'):
                kodi.log_error('laroza: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
                kodi.notify_error(kodi.t(30166))
            else:
                kodi.log_error('laroza: request failed (%s)' % e)
            return ''
        if 'Just a moment' in html[:3000]:
            kodi.log_error('laroza: Cloudflare challenge page (HTTP 200) for %s' % url)
            kodi.notify_error(kodi.t(30166))
            return ''
        m = len(html) < 600 and re.search(r'http-equiv="?refresh"?[^>]*URL=([^"\'>\s]+)', html, re.I)
        if not m:
            return html
        url = urljoin(url, unescape(m.group(1)))
    return ''


# ---------- العناوين ----------

def _is_series(full):
    t = full.strip()
    return 'الحلقة' in t or t.startswith('مسلسل') or t.startswith('برنامج')


def _show_name(full):
    """'مسلسل حدوتة منسية الحلقة 3 الثالثة' -> 'حدوتة منسية'."""
    t = unescape(full).split('الحلقة')[0]
    for w in ('مسلسل', 'برنامج') + JUNK:
        t = re.sub(r'(?<![\w\u0600-\u06FF])%s(?![\w\u0600-\u06FF])' % re.escape(w), ' ', t)
    return re.sub(r'\s+', ' ', t).strip(' -:|')


def _parse_cards(html, base):
    """[(رابط الصفحة، بوستر، العنوان الكامل)] من بطاقات القائمة."""
    out, seen = [], set()
    for blk in re.findall(r'<li class="col-xs-6[^>]*>(.*?)</li>', html, re.S):
        a = re.search(r'<a href="([^"]*video\.php\?vid=\w+)"[^>]*title="([^"]+)"', blk)
        if not a:
            continue
        link = urljoin(base, unescape(a.group(1)))
        if link in seen:
            continue
        seen.add(link)
        img = re.search(r'data-original-thumbnail="([^"]+)"', blk) or re.search(r'<img[^>]+src="([^"]+)"', blk)
        out.append((link, urljoin(base, unescape(img.group(1))) if img else '', unescape(a.group(2)).strip()))
    return out


def _rows(cards):
    rows, seen = [], set()
    for url, poster, full in cards:
        series = _is_series(full)
        name = _show_name(full) if series else titles_clean(full)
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


def titles_clean(full):
    from resources.lib import titles
    return re.sub(r'\b(?:19|20)\d{2}\b', '', titles.clean(unescape(full))).strip(' -:|')


def _next_page(html, base):
    """رابط الصفحة التالية: الرقم بعد <li class="active"> في الترقيم."""
    m = re.search(r'<li class="active">\s*<a[^>]*>(\d+)</a>', html)
    if not m:
        return ''
    nxt = str(int(m.group(1)) + 1)
    for href in re.findall(r'<a href="([^"#]+)"', html):
        href = unescape(href)
        if re.search(r'[?&]page=%s(?:&|$)' % nxt, href):
            return urljoin(base, href)
    return ''


# ---------- القوائم والبحث ----------

@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + 'category.php?cat=' + slug), icon=icons.for_string(sid)) for sid, slug in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['sUrl'] = URL_MAIN + 'search.php?keywords=' + quote(text)
    listing(p)


@route(SITE, 'list')
def listing(p):
    url = p.require('sUrl')
    html = _get(url, referer=URL_MAIN, cache_minutes=30)
    cards = _parse_cards(html, url)
    m = re.search(r'cat=([A-Za-z_-]+?)\d+(?:&|$)', url)
    if not cards and m and html:  # slug بنمرة قديمة: جرّب من غير المرة (الموقع بيحوّل للجديدة)
        url = url.replace(m.group(0), 'cat=' + m.group(1) + ('&' if m.group(0).endswith('&') else ''))
        html = _get(url, referer=URL_MAIN, cache_minutes=30)
        cards = _parse_cards(html, url)
    rows = _rows(cards)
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


# ---------- المواسم والحلقات (كلها في صفحة أي حلقة) ----------

def _num(text):
    m = re.search(r'\d+', (text or '').translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
    return int(m.group(0)) if m else None


def _season_blocks(html):
    """{رقم الموسم: [(رابط، رقم الحلقة)]} من SeasonsEpisodes، مرتبة بالرقم."""
    out = {}
    for sn, body in re.findall(r'<div class="SeasonsEpisodes"[^>]*data-serie="(\d+)"[^>]*>(.*?)</div>', html, re.S):
        eps = []
        for href, title, inner in re.findall(r'<a\s[^>]*?href="([^"]+)"[^>]*?title="([^"]*)"[^>]*>(.*?)</a>', body, re.S):
            n = _num(re.sub(r'<[^>]+>', '', inner)) or _num(title.split('الحلقة')[-1])
            if n is not None:
                eps.append((unescape(href), n))
        out[int(sn)] = sorted(set(eps), key=lambda e: e[1])
    return out


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    html = _get(sUrl, referer=URL_MAIN, cache_minutes=30)
    blocks = _season_blocks(html)
    if not blocks:  # صفحة من غير قايمة: الحلقة دي لوحدها
        p._d['season'] = p.get('season', '1')
        episodes(p)
        return
    name, poster = p.get('sName', ''), p.get('sThumbnail', '')
    rows = [items.Item('Season %d' % n, _item_url('episodes', sUrl=sUrl, sName=name, sThumbnail=poster, year=p.get('year', ''), season=str(n)),
                       poster=poster, season=str(n), mediatype='season') for n in sorted(blocks)]
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    html = _get(sUrl, referer=URL_MAIN, cache_minutes=30)
    blocks = _season_blocks(html)
    found = [(urljoin(sUrl, h), n) for h, n in blocks.get(_num(season) or 1, [])]
    if not found and not blocks:  # صفحة حلقة واحدة من غير قايمة
        found = [(sUrl, _num(p.get('episode', '1')) or 1)]
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(str(n), u) for u, n in found])
    upnext.remember_show(SITE, name, sUrl)
    rows = [items.Item('Episode %d' % n, _item_url(action, sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=str(n)),
                       poster=poster, season=season, episode=str(n), mediatype='episode', is_folder=folder) for u, n in found]
    if not rows:
        kodi.log_error('laroza episodes: 0 found on %s (season %s)' % (sUrl, season))
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _embeds(html):
    """روابط السيرفرات بالترتيب (data-embed-url ثم iframe) من غير تكرار."""
    out = []
    for u in re.findall(r'data-embed-url="([^"]+)"', html) + re.findall(r'<iframe[^>]+src="([^"]+)"', html):
        u = unescape(u).strip()
        if u.startswith('//'):
            u = 'https:' + u
        if urlsplit(u).scheme in ('http', 'https') and u not in out:
            out.append(u)
    return out


def _play_url(page, sUrl):
    m = re.search(r'href="([^"]*play\.php\?vid=\w+)"', page)
    if m:
        return urljoin(sUrl, unescape(m.group(1)))
    v = re.search(r'vid=(\w+)', sUrl)
    return urljoin(sUrl, 'play.php?vid=' + v.group(1)) if v else ''


def _collect(p):
    """([(label, 'play', 'رابط$$ريفرر')], mv). الصفحة -> play.php (Referer = الصفحة) -> السيرفرات."""
    sUrl = p.require('sUrl')
    page = _get(sUrl, referer=URL_MAIN)
    mv = meta.carry(p, page=sUrl)
    play = _play_url(page, sUrl)
    html = _get(play, referer=sUrl) if play else ''
    links = _embeds(html) or _embeds(page)
    servers = []
    for n, u in enumerate(links, 1):
        if hosters.is_blocked(u, ''):
            continue
        host = urlsplit(u).netloc.lower().split(':')[0]
        host = host[4:] if host.startswith('www.') else host
        servers.append(('%s %d' % (host, n), 'play', '%s$$%s' % (u, quote(play or sUrl, safe=Q))))
    servers = hosters.order(servers)
    if not servers:
        kodi.log_error('laroza hosts: no servers on %s (play page %s)' % (sUrl, play))
        return None, mv
    kodi.log('laroza hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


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
    stream = playback._stream_for('play', p.require('spec'))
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
