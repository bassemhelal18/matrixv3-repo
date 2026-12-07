# -*- coding: utf-8 -*-
"""topcinema.py - موقع TopCinema (النطاق الحالي: topcinemaa.tv، topcinema.io بيحوّل له).
Same interface as the other sites: menu / list / search / seasons / episodes /
hosts / pick. Written fresh for V3 from the live site (Nov 27, 2026).

How the site is laid out (live):
  - listing: <div class="Small--Box"><a href title> .. data-src=POSTER .. <h3 class="title">
    pages: <ul class="page-numbers"> the <li> after the active one is the next page.
  - movie: URL + 'watch/' has the server list: <li data-id data-server><span>NAME</span>
    each server = POST wp-content/themes/movies2023/Ajaxat/Single/Server.php  (id, i) -> <iframe src>
  - series: /series/<name>/ lists the seasons (Small--Box Season), a season page lists
    its episodes in section.allepcont (<a href> + <div class="epnum">). Episode URL + 'watch/'.
  - search: /search/?query=..&type=movies|series. The series search returns EPISODE cards,
    so we group them by show name and open the show from the episode page (breadcrumb).
  - Cloudflare may challenge a plain client. Never bypassed: a refused request is logged and shown as a notice.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, unquote, urljoin, urlsplit

from resources.lib import hosters, http, icons, items, kodi, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'topcinema'
DOMAIN = sitecfg.domain('topcinema')
URL_MAIN = 'https://' + DOMAIN + '/'
SERVER_PATH = 'wp-content/themes/movies2023/Ajaxat/Single/Server.php'

# الأقسام من قايمة الموقع الحي (من غير الأنمي: مش مطلوب)
SECTIONS = [
    (30157, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a-8/'),   # أفلام أجنبي
    (30160, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d8%b3%d9%8a%d9%88%d9%8a/'),     # أفلام آسيوي
    (30012, 'netflix-movies/'),                                                              # أفلام نتفليكس
    (30162, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a/'),  # مسلسلات أجنبي
    (30163, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a7%d8%b3%d9%8a%d9%88%d9%8a%d8%a9/'),  # مسلسلات آسيوي
    (30022, 'netflix-series/?cat=7'),                                                        # مسلسلات نتفليكس أجنبي
    (30187, 'netflix-series/?cat=9'),                                                        # مسلسلات نتفليكس آسيوي
]

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0.0.0 Safari/537.36')
BROWSER_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'ar,en-US;q=0.9,en;q=0.8',
    'Accept-Encoding': 'gzip',
}
JUNK_WORDS = ('اون لاين', 'اونلاين', 'مترجمة', 'مترجم', 'مدبلجة', 'مدبلج', 'فيلم', 'مسلسل')


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _headers():
    return dict(BROWSER_HEADERS)


def _get(url, **kw):
    """يحمّل صفحة. '' لو فشل (واللوج بيقول السبب). فحص Cloudflare بيتعرض جوه http.fetch."""
    try:
        html = http.fetch(url, headers=_headers(), cookies=SITE, **kw)
    except http.FetchError as e:
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.log_error('topcinema: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
            kodi.notify_error(kodi.t(30166))
        else:
            kodi.log_error('topcinema: request failed (%s)' % e)
        return ''
    if 'Just a moment' in html[:3000]:
        kodi.log_error('topcinema: Cloudflare challenge page (HTTP 200) for %s' % url)
        kodi.notify_error(kodi.t(30166))
        return ''
    kodi.log('topcinema: OK %d bytes %s' % (len(html), url))
    return html


def _digits(text, default=''):
    m = re.search(r'\d+', text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
    return m.group(0) if m else default


def _clean_title(name):
    """يشيل كلام الموقع الزيادة من العنوان ويطلع السنة. (مسلسل X الموسم 2 الحلقة 5 -> X)"""
    name = unescape(name)
    name = name.split('الموسم')[0].split('الحلقة')[0]
    for w in JUNK_WORDS:
        name = name.replace(w, '')
    year = ''
    m = re.search(r'(?<!\d)((?:19|20)\d{2})\b', name)
    if m:
        year = m.group(1)
        name = name.replace(year, '')
    return re.sub(r'\s+', ' ', name).strip(' -:'), year


def _is_series(url, title):
    return '/series/' in url or 'مسلسل' in title or 'الحلقة' in title


def _is_episode(title):
    return 'الحلقة' in title


def _parse_cards(html):
    """كل كارت لوحده: (رابط، بوستر، عنوان كامل). مكرر الرابط بيتشال."""
    out, seen = [], set()
    for block in re.split(r'<div class="Small--Box[^"]*">', html)[1:]:
        href = re.search(r'<a\s[^>]*?href="([^"]+)"', block)
        title = re.search(r'<h3 class="title">([^<]*)</h3>', block) or re.search(r'<a\s[^>]*?title="([^"]+)"', block)
        if not href or not title:
            continue
        poster = re.search(r'data-src="([^"]+)"', block)
        url = urljoin(URL_MAIN, unescape(href.group(1)))
        if url in seen:
            continue
        seen.add(url)
        out.append((url, poster.group(1) if poster and poster.group(1) else '', unescape(title.group(1))))
    return out


def _next_page(html):
    """رابط الصفحة اللي بعد الصفحة النشطة في ul.page-numbers."""
    m = re.search(r'<li class=["\']active["\']>.*?</li>\s*<li><a href="([^"]+)">\s*(?:\d+|&raquo;)', html, re.S)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid))
            for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _rows(cards, group_episodes=False):
    """كروت -> صفوف. في البحث: كروت الحلقات بتتجمّع باسم المسلسل (action=show)."""
    rows, seen = [], set()
    for url, poster, full in cards:
        title, year = _clean_title(full)
        series = _is_series(url, full)
        key = (title.casefold(), series, '' if series else year)
        if not title or key in seen:
            continue
        seen.add(key)
        if series:
            action = 'show' if _is_episode(full) else 'seasons'  # كارت حلقة: نفتح المسلسل من صفحتها
            rows.append(items.Item(title, _item_url(action, sUrl=url, sName=title, sThumbnail=poster, year=year, mt='tvshow'),
                                   poster=poster, year=year, mediatype='tvshow'))
        else:
            action, folder = playback.row_target()
            rows.append(items.Item(title, _item_url(action, sUrl=url, sName=title, sThumbnail=poster, year=year, mt='movie'),
                                   poster=poster, year=year, mediatype='movie', is_folder=folder))
    return rows


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['search'] = text
    listing(p)


@route(SITE, 'list')
def listing(p):
    wanted = p.get('search', '')
    cards = []
    if wanted:  # أفلام ومسلسلات: طلبين (بحث المسلسلات بيرجّع حلقات)
        for kind in ('movies', 'series'):
            html = _get(URL_MAIN + 'search/?query=%s&type=%s' % (quote(wanted), kind), referer=URL_MAIN)
            cards += _parse_cards(html)
        html = ''
    else:
        html = _get(p.require('sUrl'), referer=URL_MAIN, cache_minutes=60)
        cards = _parse_cards(html)
    rows = _rows(cards)
    if not rows:
        if html or wanted:
            kodi.notify('MatrixV3', kodi.t(30054))  # مفيش نتايج
        items.directory([])
        return
    meta.add_tmdb(rows)
    nxt = '' if wanted else _next_page(html)
    if nxt:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


# ---------- المواسم والحلقات ----------

def _show_from_episode(page):
    """رابط المسلسل (مش الموسم) من فتات الخبز في صفحة الحلقة: أول رابط /series/."""
    m = re.search(r'href="(https?://[^"]+/series/[^"]+)"', page)
    return unescape(m.group(1)) if m else ''


@route(SITE, 'show')
def show(p):
    """نتيجة بحث جت على حلقة: نفتح صفحتها، نلاقي المسلسل، ونعرض مواسمه."""
    page = _get(p.require('sUrl'), referer=URL_MAIN)
    link = _show_from_episode(page)
    if not link:
        kodi.log_error('topcinema show: no series link on %s' % p.get('sUrl'))
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    p._d['sUrl'] = link
    seasons(p)


def _season_entries(sUrl):
    """[{season, sUrl}] مرتبة بالرقم من صفحة المسلسل. لو مفيش قايمة مواسم: الصفحة نفسها موسم واحد."""
    html = _get(sUrl, referer=URL_MAIN)
    out, nums = [], set()
    for url, label in re.findall(r'<div class="Small--Box Season">\s*<a href="([^"]+)".*?<div class="epnum">(.*?)</div>', html, re.S):
        num = _digits(re.sub(r'<[^>]+>', '', label), '1')
        if num in nums:
            continue
        nums.add(num)
        out.append({'season': num, 'sUrl': urljoin(URL_MAIN, unescape(url))})
    if not out:
        out.append({'season': '1', 'sUrl': sUrl})
    out.sort(key=lambda e: int(e['season']))
    return out


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    name = p.get('sName', '')
    poster = p.get('sThumbnail', '')
    rows = [items.Item('Season ' + e['season'],
                       _item_url('episodes', sUrl=e['sUrl'], sName=name, sThumbnail=poster, year=p.get('year', ''), season=e['season']),
                       poster=poster, season=e['season'], mediatype='season')
            for e in _season_entries(sUrl)]
    kodi.log('topcinema seasons: %d for %s' % (len(rows), name))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _fetch_episodes(sUrl):
    """[(رابط، رقم)] من section.allepcont في صفحة الموسم، مرتبة بالرقم."""
    html = _get(sUrl, referer=URL_MAIN)
    start = html.find('<section class="allepcont')
    block = html[start:html.find('</section>', start)] if start >= 0 else ''
    found, nums = [], set()
    for i, (url, label) in enumerate(re.findall(r'<a href="([^"]+)"[^>]*>.*?<div class="epnum">(.*?)</div>', block, re.S), 1):
        num = _digits(re.sub(r'<[^>]+>', '', label), str(i))
        if num in nums:
            continue
        nums.add(num)
        found.append((urljoin(URL_MAIN, unescape(url)), num))
    found.sort(key=lambda f: int(f[1]))
    return found


def _next_season_first(name, season, show_url):
    """أول حلقة في أقرب موسم بعد الحالي: (موسم، رقم، رابط، كل الحلقات) أو None. (Up Next)"""
    for e in _season_entries(show_url):
        if int(e['season']) > int(season or 0):
            found = _fetch_episodes(e['sUrl'])
            if found:
                pairs = [(n, u) for u, n in found]
                return e['season'], pairs[0][0], pairs[0][1], pairs
    return None


upnext.NEXT_SEASON[SITE] = _next_season_first


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    poster = p.get('sThumbnail', '')
    season = p.get('season', '1')
    name = p.get('sName', '')
    found = _fetch_episodes(sUrl)
    action, folder = playback.row_target()
    upnext.remember(SITE, name, season, [(n, u) for u, n in found])
    upnext.remember_show(SITE, name, sUrl)
    rows = [items.Item('Episode ' + num,
                       _item_url(action, sUrl=url, sName=name, sThumbnail=poster, year=p.get('year', ''),
                                 mt='episode', season=season, episode=num),
                       poster=poster, season=season, episode=num, mediatype='episode', is_folder=folder)
            for url, num in found]
    kodi.log('topcinema episodes: %d for season %s of %s' % (len(rows), season, name))
    if not rows:
        kodi.log_error('topcinema episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    upnext.remember_tmdb(SITE, name, rows[0].tmdb_id if rows else '')
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _watch_url(url):
    return url if url.rstrip('/').endswith('/watch') else url.rstrip('/') + '/watch/'


def _server_list(page):
    """[(id، رقم السيرفر، اسمه)] من صفحة المشاهدة."""
    return [(i, s, unescape(n).strip()) for i, s, n in
            re.findall(r'<li data-id="(\d+)" data-server="(\d+)"[^>]*>.*?<span>([^<]+)</span>', page, re.S)]


def _download_servers(sUrl):
    """روابط التحميل من صفحة URL + download/ كسيرفرات "[DL] اسم - جودة". ملفات الرفع المدفوعة بتتشال (hosters.py)."""
    base = sUrl.rstrip('/') + '/'
    html = _get(base + 'download/', referer=base)
    out = []
    for url, name, quality in re.findall(r'<a[^>]+href="([^"]+)"[^>]*class="downloadsLink[^"]*"[^>]*>.*?<span>([^<]*)</span>\s*<p>([^<]*)</p>', html, re.S):
        out.append(('[DL] %s - %s' % (unescape(name).strip(), unescape(quality).strip()), 'tcmirror',
                    '%s$$https://%s/' % (unescape(url), urlsplit(base).netloc)))
    return hosters.keep(out)


def _servers_for(sUrl):
    """كل سيرفرات الفيلم/الحلقة: [(label, kind, spec)]. None لو مفيش سيرفرات.
    كل سيرفر بيتحل وقت التشغيل بس (طلب واحد)، مش كلهم مرة واحدة."""
    watch = _watch_url(sUrl)
    page = _get(watch, referer=URL_MAIN)
    servers = [(name, 'tcserver', '%s|%s|%s' % (i, s, watch)) for i, s, name in _server_list(page)]
    if not servers:
        kodi.log_error('topcinema hosts: no servers on %s (page %d bytes)' % (watch, len(page)))
        return None
    servers += _download_servers(sUrl)
    kodi.log('topcinema hosts: %d servers for %s' % (len(servers), sUrl))
    return servers


def _collect(p):
    """كل السيرفرات: ([(label, 'tcserver', 'id|i|صفحة')], mv). None لو مفيش سيرفرات."""
    sUrl = p.require('sUrl')
    return _servers_for(sUrl), meta.carry(p, page=sUrl)


def _iframe_of(spec):
    """'id|i|صفحة' -> رابط الـiframe من Server.php ('' لو فشل)."""
    sid, num, watch = spec.split('|', 2)
    host = urlsplit(watch).netloc
    html = http.fetch('https://%s/%s' % (host, SERVER_PATH), headers=_headers(), cookies=SITE, ajax=True,
                      referer=watch, post={'id': sid, 'i': num})
    m = re.search(r'<iframe[^>]+src=["\']([^"\']+)["\']', html)
    if not m:
        return ''
    link = unescape(m.group(1)).strip()
    return 'https:' + link if link.startswith('//') else link


def _stream_server(spec):
    """سيرفر الموقع -> iframe -> المحللات (V3 ثم ResolveURL ثم محلل V3 العام)."""
    link = _iframe_of(spec)
    if not link:
        kodi.log_error('topcinema: server gave no iframe (%s)' % spec.split('|')[1])
        return ''
    kodi.log('topcinema: server -> %s' % urlsplit(link).netloc)
    stream = resolve.resolve_stream(link, quiet=True)
    if stream:
        return stream
    # بعض الهوستات (okstream, vidtube) مقفولة على الموقع: نعيد مرة بـReferer صفحة TopCinema ($$ زي ResolveURL)
    kodi.log('topcinema: retry %s with the site as Referer' % urlsplit(link).netloc)
    return resolve.resolve_stream('%s$$https://%s/' % (link, urlsplit(spec.split('|', 2)[2]).netloc))


playback.STREAMERS['tcserver'] = _stream_server


def _stream_download(spec):
    """رابط تحميل -> المحللات (V3 ثم ResolveURL ثم محلل V3 العام). مرة ثانية بـReferer صفحة TopCinema."""
    url, _, referer = spec.partition('$$')
    kodi.log('topcinema: download link -> %s' % urlsplit(url).netloc)
    return resolve.resolve_stream(url, quiet=True) or resolve.resolve_stream('%s$$%s' % (url, referer))


playback.STREAMERS['tcmirror'] = _stream_download


@route(SITE, 'hosts')
def hosts(p):
    """قايمة السيرفرات (وضع list)."""
    servers, mv = _collect(p)
    if not servers:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    full = meta.item_fields(meta.for_play(mv))
    rows = [items.Item(label, _item_url('server', spec=link, **mv), is_folder=False, **full)
            for label, kind, link in servers]
    items.directory(rows, content='videos')


def _same_title_others(p, spec):
    """باقي سيرفرات نفس الفيلم/الحلقة (بترتيب القايمة) من غير السيرفر ده."""
    sUrl = p.get('page', '')
    servers = (_servers_for(sUrl) or []) if sUrl else []
    return [s for s in servers if s[2] != spec]


@route(SITE, 'server')
def server(p):
    """سيرفر من القايمة: نحله ونشغّله. قبل التشغيل: لو الرابط اترفض (SSL/اتصال/404) بنجرّب سيرفر تاني لنفس الفيلم."""
    spec = p.require('spec')
    stream = _stream_download(spec) if '$$' in spec else _stream_server(spec)
    if not stream or http.refused(http.probe(stream)):
        kodi.log_error('topcinema: the chosen server did not open before start, trying others of this title')
        nxt = playback.first_working(_same_title_others(p, spec))
        if nxt:
            stream = nxt[1]
    if not stream:
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.start(stream, p)


@route(SITE, 'pick')
def pick(p):
    """اختيار السيرفر وقت التشغيل: dialog أو auto."""
    servers, mv = _collect(p)
    if not servers:
        kodi.log_error('topcinema pick: no servers')
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play(servers, dict(mv, site=SITE), p.get('mode') or playback.mode())
