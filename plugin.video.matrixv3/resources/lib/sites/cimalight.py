# -*- coding: utf-8 -*-
"""cimalight.py - موقع Cimalight (النطاق الافتراضي: e.cimalight.co).
Ported from MatrixV2 (sites/cimalight.py), list/search/seasons/episodes/download page checked on live pages (Nov 27, 2026).
  - listing: <li class="col-xs-6 col-sm-4 col-md-3"><a href title><img src>; next: the <li class="active"> + the following link.
  - /watch.php?vid=ID = movie or episode (cards are mostly episodes: grouped by show name, like V2).
  - seasons: <button onclick="openCity(.., 'SeasonN')"> on an episode page; the episodes of a season are the <a> inside id="SeasonN".
  - search: POST ajax-search.php (queryString) -> <li data-video-id><a href=watch.php?vid=..>.
  - servers: downloads.php?vid=ID (external hosts, lockers hidden; larhu.com gives quality links) and the page's "xtgo" link
    (an outside page with data-embed servers). NOT device-verified: the xtgo page answers Cloudflare for my server.
  - No Cloudflare solving: a refused request is logged and shown as a notice.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

from resources.lib import multiup, hosters, http, icons, items, kodi, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'cimalight'
DOMAIN = sitecfg.domain('cimalight')
URL_MAIN = 'https://' + DOMAIN + '/'
# أقسام V2 من غير الأنمي (anime-movies1 متشال)
SECTIONS = [
    (30157, 'category.php?cat=english-movies2'),
    (30011, 'category.php?cat=arabic-movies10'),
    (30162, 'category.php?cat=english-series7'),
    (30021, 'category.php?cat=arabic-series18'),
    (30032, 'category.php?cat=ramadan-2026'),
]
JUNK_WORDS = ('مترجمة', 'مترجم', 'ماي سيما', 'فور سيما', 'فيلم', 'مسلسل', ' HD', 'كامل', 'اون لاين')
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0.0.0 Safari/537.36')


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    try:
        html = http.fetch(url, cookies=SITE, **kw)
    except http.FetchError as e:
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.log_error('cimalight: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
            kodi.notify_error(kodi.t(30166))
        else:
            kodi.log_error('cimalight: request failed (%s)' % e)
        return ''
    if 'Just a moment' in html[:3000]:
        kodi.log_error('cimalight: Cloudflare challenge page (HTTP 200) for %s' % url)
        kodi.notify_error(kodi.t(30166))
        return ''
    return html


def _clean_title(name):
    name = unescape(name).replace('الجزء', 'الموسم')
    name = name.split('الموسم')[0].split('الحلقة')[0].split('حلقة')[0]
    for w in JUNK_WORDS:
        name = name.replace(w, '')
    year = ''
    m = re.search(r'(?<!^)(?<!\d)((?:19|20)\d{2})\b', name)
    if m:
        year = m.group(1)
        name = name.replace(year, '')
    return re.sub(r'\s+', ' ', name).strip(' -:'), year


def _is_series(title):
    return any(w in title for w in ('مسلسل', 'حلقة', 'series', 'episodes'))


def _parse_cards(html):
    return [(urljoin(URL_MAIN, unescape(u)), urljoin(URL_MAIN, unescape(img)), unescape(t)) for u, t, img in
            re.findall(r'<li class="col-xs-6 col-sm-4 col-md-3">.*?<a href="(.*?)" title="(.*?)".*?<img src="(.*?)" alt', html, re.S)]


def _next_page(html):
    m = re.search(r'<li class="active">.+?href="#".+?href="([^"]+)', html, re.S)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _rows(cards):
    rows, seen = [], set()
    for url, poster, full in cards:
        name, year = _clean_title(full)
        series = _is_series(full)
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


def _search_cards(text):
    """POST ajax-search.php (queryString) -> [(رابط، '', عنوان)]."""
    html = ''
    try:
        html = http.fetch(URL_MAIN + 'ajax-search.php', post={'queryString': text}, ajax=True, referer=URL_MAIN, cookies=SITE,
                          headers={'Origin': URL_MAIN.rstrip('/')})
    except http.FetchError as e:
        kodi.log_error('cimalight: search failed (%s) %s' % (e, e.detail))
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.notify_error(kodi.t(30166))
    return [(urljoin(URL_MAIN, unescape(u)), '', unescape(t)) for u, t in
            re.findall(r'data-video-id="[^"]*"[^>]*>\s*<a href="([^"]*watch\.php\?vid=[^"]+)"[^>]*>([^<]+)</a>', html)]


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    rows = _rows(_search_cards(text))
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    meta.add_tmdb(rows)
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
    meta.add_tmdb(rows)
    nxt = _next_page(html)
    if nxt:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


# ---------- المواسم والحلقات ----------

def _season_tabs(html):
    """[(id التاب 'Season1', رقم الموسم)] من أزرار openCity."""
    out, seen = [], set()
    for tab, label in re.findall(r"openCity.+?'(.*?)'.*?>(.+?)</button>", html, re.S):
        m = re.search(r'\d+', unescape(label))
        num = m.group(0) if m else '1'
        if tab not in seen:
            seen.add(tab)
            out.append((tab, num))
    return out


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    html = _get(sUrl, referer=URL_MAIN)
    tabs = _season_tabs(html)
    if not tabs:
        kodi.log_error('cimalight seasons: no season tabs on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    name, poster = p.get('sName', ''), p.get('sThumbnail', '')
    rows = [items.Item('Season ' + n, _item_url('episodes', sUrl=sUrl, sName=name, sThumbnail=poster, year=p.get('year', ''), season=n, tab=t),
                       poster=poster, season=n, mediatype='season') for t, n in sorted(tabs, key=lambda x: int(x[1]))]
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _episodes_in(html, tab):
    """[(رابط، رقم)] من الـ<a> جوه id="SeasonN" (لحد </div>)، بدون تكرار، مرتبة."""
    start = html.find('id="%s"' % tab)
    block = html[start:html.find('</div>', start)] if start >= 0 else ''
    found, seen = [], set()
    for url, label in re.findall(r'href="(.*?)".*?.>(.*?)</a>', block, re.S):
        url = urljoin(URL_MAIN, unescape(url))
        m = re.search(r'\d+', re.sub(r'<[^>]+>', '', unescape(label)))
        if m and url not in seen:
            seen.add(url)
            found.append((url, m.group(0)))
    nums = {}
    for u, n in found:  # الحلقة المتكررة (نفس الرقم): الأولى بس
        nums.setdefault(n, u)
    return sorted(((u, n) for n, u in nums.items()), key=lambda f: int(f[1]))


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    found = _episodes_in(_get(sUrl, referer=URL_MAIN), p.get('tab', 'Season1'))
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(n, u) for u, n in found])
    rows = [items.Item('Episode ' + n, _item_url(action, sUrl=u, sName=name, sThumbnail=poster, year=p.get('year', ''), mt='episode', season=season, episode=n),
                       poster=poster, season=season, episode=n, mediatype='episode', is_folder=folder) for u, n in found]
    if not rows:
        kodi.log_error('cimalight episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _host_name(url):
    parts = urlsplit(url).netloc.split('.')
    return parts[-2] if len(parts) >= 2 else urlsplit(url).netloc


def _download_hosts(html):
    """روابط downloads.php: <a rel="nofollow" href target="_blank">."""
    out = []
    for link in re.findall(r'<a rel="nofollow" href="(.*?)" target="_blank">', html):
        link = unescape(link)
        link = 'https:' + link if link.startswith('//') else link
        if link.startswith('http') and 'youtube' not in link:
            out.append(link)
    return out


def _larhu_links(html):
    """صفحة larhu.com: [(رابط، جودة)] من download-box."""
    start = html.find('<div class="download-box">')
    block = html[start:html.find('</div>', start)] if start >= 0 else ''
    return [(unescape(u), q.strip()) for u, q in re.findall(r'href="(.*?)".*?class="btn btn-quality">.*?Download Quality.*?(\d+p)', block, re.S)]


def _embeds(html):
    """data-embed من صفحة xtgo."""
    out = []
    for e in re.findall(r'data-embed="(.*?)"', html.replace('&#39;', "'")):
        e = unescape(e)
        e = 'https:' + e if e.startswith('//') else e
        if e.startswith('http') and 'youtube' not in e:
            out.append(e)
    return out


def _xtgo(html):
    m = re.search(r'<a class="xtgo" href="([^"]+)"', html)
    return unescape(m.group(1)).replace('&amp;', '&') if m else ''


def _collect(p):
    """كل السيرفرات: ([(label, kind, رابط)], mv). 'clmirror' = هوست للمحللات، 'cldirect' = رابط جاهز بهيدرز."""
    sUrl = p.require('sUrl')
    mv = meta.carry(p, page=sUrl)
    servers, seen = [], set()
    for link in _download_hosts(_get(sUrl.replace('watch.php', 'downloads.php'), referer=URL_MAIN)):
        if 'larhu.com' in link:
            suffix = '|user-agent=%s&referer=%s&verifypeer=false' % (UA, link.split('play')[0])
            for u, q in _larhu_links(_get(link, referer=URL_MAIN)):
                if u not in seen:
                    seen.add(u)
                    servers.append(('%s %s' % (_host_name(u), q), 'cldirect', u + suffix))
        elif 'multiup.io' in link:  # قايمة ميرورز: بنعرض الهوستات اللي مش lockers
            for _h, m_link in multiup.expand(link):
                if m_link not in seen and not hosters.is_blocked(m_link):
                    seen.add(m_link)
                    servers.append((_host_name(m_link), 'clmirror', '%s$$%s' % (m_link, URL_MAIN)))
        elif link not in seen and not hosters.is_blocked(link):
            seen.add(link)
            servers.append((_host_name(link), 'clmirror', '%s$$%s' % (link, URL_MAIN)))
    page = _get(sUrl, referer=URL_MAIN)
    go = _xtgo(page)
    if go:
        for e in _embeds(_get(go, referer=URL_MAIN, headers={'User-Agent': UA})):
            if e not in seen and not hosters.is_blocked(e):
                seen.add(e)
                servers.append((_host_name(e), 'clmirror', '%s$$%s' % (e, URL_MAIN)))
    if not servers:
        kodi.log_error('cimalight hosts: no servers on %s' % sUrl)
        return None, mv
    servers = hosters.order(servers)
    kodi.log('cimalight hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    url, _, referer = spec.partition('$$')
    for alt in hosters.embed_forms(url):  # /d/ -> شكل embed أولاً، وبعدين الأصلي
        kodi.log('cimalight: trying embed form first (%s)' % urlsplit(alt).netloc)
        got = resolve.resolve_stream(alt, quiet=True) or (resolve.resolve_stream('%s$$%s' % (alt, referer), quiet=True) if referer else '')
        if got:
            return got
    kodi.log('cimalight: mirror -> %s' % urlsplit(url).netloc)
    return resolve.resolve_stream(url, quiet=True) or (resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else '')


playback.STREAMERS['clmirror'] = _stream_mirror
playback.STREAMERS['cldirect'] = lambda spec: spec.replace(' ', '%20')  # رابط جاهز مع هيدرز (زي V2)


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
    spec = p.require('spec')
    stream = playback.STREAMERS[p.get('kind') or 'clmirror'](spec)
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
