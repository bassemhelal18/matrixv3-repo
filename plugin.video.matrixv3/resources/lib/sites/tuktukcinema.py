# -*- coding: utf-8 -*-
"""tuktukcinema.py - موقع Tuktukcinema (النطاق الافتراضي: tuktukcinemas.com).
Same interface as the other sites: menu / list / search / seasons / episodes / hosts / pick.
Written fresh for V3 from the live pages (Nov 27, 2026) and the V2 module's decode().

How the site is laid out (live):
  - listing / search: <div class="Block--Item"><a href title> .. <img src>. Next page: <a class="next page-numbers">.
  - series page (/series/..): season cards (section.SeriesSeasons) + the latest season's episodes.
    A season page lists its episodes: <a class="SeriesEpisodeCard" href> .. <div class="SeriesEpisodeNumber"><strong>N.
  - search returns EPISODE cards for series: grouped by show name; the show link is on the episode page.
  - watch page: <li data-link="<reversed base64>0REL0Y&..."> per server (decode like V2), usually a MegaMax /iframe/ID.
  - download block: <a href=".../go.php?u=<base64>"> (usually MegaMax /download/ID). No solver, no key.
  - A Cloudflare challenge is never bypassed: it is logged and shown as a notice.
"""
import base64
import re
import sys
from html import unescape
from urllib.parse import parse_qs, quote, unquote, urljoin, urlsplit

from resources.lib import hosters, http, icons, items, kodi, megamax, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'tuktukcinema'
DOMAIN = sitecfg.domain('tuktukcinema')
URL_MAIN = 'https://' + DOMAIN + '/'

# الأقسام من قايمة الموقع الحي (من غير الأنمي والأطفال)
SECTIONS = [
    (30157, 'category/movies-2/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a/'),     # أفلام أجنبي
    (30160, 'category/movies-2/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d8%b3%d9%8a%d9%88%d9%8a/'),     # أفلام آسيوي
    (30014, 'category/movies-2/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%aa%d8%b1%d9%83%d9%8a/'),           # أفلام تركي
    (30159, 'category/movies-2/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d9%87%d9%86%d8%af%d9%89/'),           # أفلام هندي
    (30158, 'category/movies-2/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d9%85%d8%af%d8%a8%d9%84%d8%ac%d8%a9/'),  # أفلام مدبلجة
    (30012, 'channel/film-netflix-1/'),                                                              # أفلام نتفليكس
    (30162, 'sercat/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a/'),     # مسلسلات أجنبي
    (30163, 'sercat/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a3%d8%b3%d9%8a%d9%88%d9%8a/'),     # مسلسلات آسيوي
    (30023, 'sercat/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%aa%d8%b1%d9%83%d9%8a/'),           # مسلسلات تركي
    (30028, 'sercat/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d9%87%d9%86%d8%af%d9%8a/'),           # مسلسلات هندي
    (30164, 'sercat/%d8%a8%d8%b1%d8%a7%d9%85%d8%ac-%d8%aa%d9%84%d9%81%d8%b2%d9%8a%d9%88%d9%86%d9%8a%d8%a9/'),  # برامج
    (30022, 'channel/series-netflix-2/'),                                                            # مسلسلات نتفليكس
]

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0.0.0 Safari/537.36')
BROWSER_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'ar,en-US;q=0.9,en;q=0.8',
    'Accept-Encoding': 'gzip',
}
JUNK_WORDS = ('اون لاين', 'اونلاين', 'مترجمة', 'مترجم', 'مدبلجة', 'مدبلج', 'فيلم', 'مسلسل', 'برنامج')


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    """يحمّل صفحة. '' لو فشل (واللوج بيقول السبب). فحص Cloudflare بيتعرض جوه http.fetch."""
    try:
        html = http.fetch(url, headers=dict(BROWSER_HEADERS), cookies=SITE, **kw)
    except http.FetchError as e:
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.log_error('tuktukcinema: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
            kodi.notify_error(kodi.t(30166))
        else:
            kodi.log_error('tuktukcinema: request failed (%s)' % e)
        return ''
    if 'Just a moment' in html[:3000]:
        kodi.log_error('tuktukcinema: Cloudflare challenge page (HTTP 200) for %s' % url)
        kodi.notify_error(kodi.t(30166))
        return ''
    kodi.log('tuktukcinema: OK %d bytes %s' % (len(html), url))
    return html


def _digits(text, default=''):
    m = re.search(r'\d+', text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
    return m.group(0) if m else default


def _clean_title(name):
    """يشيل كلام الموقع الزيادة من العنوان ويطلع السنة. (مسلسل X الموسم الرابع الحلقة 2 -> X)"""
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
    return '/series/' in unquote(url) or 'مسلسل' in title or 'الحلقة' in title


def _is_episode(title):
    return 'الحلقة' in title


def _parse_cards(html):
    """كل كارت لوحده: (رابط، بوستر، عنوان كامل). مكرر الرابط بيتشال. الكروت جوه صفحة المسلسل (SeriesPosterCard) برا القايمة."""
    out, seen = [], set()
    for block in re.split(r'<div class="Block--Item[^"]*">', html)[1:]:
        href = re.search(r'<a\s[^>]*?href="([^"]+)"', block)
        title = re.search(r'<a\s[^>]*?title="([^"]+)"', block)
        if not href or not title:
            continue
        poster = re.search(r'<img[^>]+?(?:data-src|src)="([^"]+)"', block)
        url = urljoin(URL_MAIN, unescape(href.group(1)))
        if url in seen:
            continue
        seen.add(url)
        out.append((url, poster.group(1) if poster else '', unescape(title.group(1))))
    return out


def _next_page(html):
    m = re.search(r'<a class="next page-numbers"[^>]*href="([^"]+)"', html)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path), icon=icons.for_string(sid))
            for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _rows(cards):
    """كروت -> صفوف. كارت حلقة (من البحث) بيتجمّع باسم المسلسل (action=show)."""
    rows, seen = [], set()
    for url, poster, full in cards:
        title, year = _clean_title(full)
        series = _is_series(url, full)
        key = (title.casefold(), series, '' if series else year)
        if not title or key in seen:
            continue
        seen.add(key)
        if series:
            action = 'show' if _is_episode(full) else 'seasons'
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
    p._d['sUrl'] = URL_MAIN + '?s=' + quote(text)
    listing(p)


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

def _show_from_episode(page):
    """رابط المسلسل (مش الموسم) من فتات الخبز في صفحة الحلقة: أول رابط /series/."""
    m = re.search(r'href="(https?://[^"]+/series/[^"]+)"', page)
    return unescape(m.group(1)) if m else ''


@route(SITE, 'show')
def show(p):
    """نتيجة بحث جت على حلقة: نفتح صفحتها، نلاقي المسلسل، ونعرض مواسمه."""
    link = _show_from_episode(_get(p.require('sUrl'), referer=URL_MAIN))
    if not link:
        kodi.log_error('tuktukcinema show: no series link on %s' % p.get('sUrl'))
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    p._d['sUrl'] = link
    seasons(p)


def _season_entries(sUrl):
    """[{season, sUrl}] مرتبة بالرقم من section.SeriesSeasons. مفيش قايمة: الصفحة نفسها موسم واحد."""
    html = _get(sUrl, referer=URL_MAIN)
    start = html.find('class="SeriesSeasons"')
    block = html[start:html.find('</section>', start)] if start >= 0 else ''
    out, nums = [], set()
    for url, label in re.findall(r'<a\s+href="([^"]+)"\s+title="([^"]*)"', block):
        num = _digits(label, '')
        if not num or num in nums:
            continue
        nums.add(num)
        out.append({'season': num, 'sUrl': urljoin(URL_MAIN, unescape(url))})
    if not out:
        out.append({'season': '1', 'sUrl': sUrl})
    out.sort(key=lambda e: int(e['season']))
    return out


@route(SITE, 'seasons')
def seasons(p):
    name = p.get('sName', '')
    poster = p.get('sThumbnail', '')
    rows = [items.Item('Season ' + e['season'],
                       _item_url('episodes', sUrl=e['sUrl'], sName=name, sThumbnail=poster, year=p.get('year', ''), season=e['season']),
                       poster=poster, season=e['season'], mediatype='season')
            for e in _season_entries(p.require('sUrl'))]
    kodi.log('tuktukcinema seasons: %d for %s' % (len(rows), name))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _fetch_episodes(sUrl):
    """[(رابط، رقم)] من SeriesEpisodeCard في صفحة الموسم، مرتبة بالرقم."""
    html = _get(sUrl, referer=URL_MAIN)
    start = html.find('class="SeriesEpisodesGrid"')
    block = html[start:] if start >= 0 else ''
    found, nums = [], set()
    for i, m in enumerate(re.finditer(r'<a class="SeriesEpisodeCard" href="([^"]+)"(.*?)</a>', block, re.S), 1):
        n = re.search(r'<strong>\s*([^<]+?)\s*</strong>', m.group(2))
        num = _digits(n.group(1), str(i)) if n else str(i)
        if num in nums:
            continue
        nums.add(num)
        found.append((urljoin(URL_MAIN, unescape(m.group(1))), num))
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
    kodi.log('tuktukcinema episodes: %d for season %s of %s' % (len(rows), season, name))
    if not rows:
        kodi.log_error('tuktukcinema episodes: 0 found on %s' % sUrl)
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

def _decode(value):
    """V2 decode(): نقطع عند 0REL0Y& ، نعكس النص، base64 -> الرابط. '' لو مش مفهوم."""
    raw = unescape(value).split('0REL0Y&')[0][::-1]
    try:
        text = base64.b64decode(raw + '=' * (-len(raw) % 4)).decode('utf-8', 'ignore').strip()
    except Exception:
        return ''
    return text if text.startswith(('http://', 'https://', '//')) else ''


def _server_links(page):
    """[(اسم، رابط)] من <li data-link> في قايمة المشاهدة."""
    out = []
    for link, name in re.findall(r'<li\s[^>]*?data-link="([^"]+)"[^>]*>(.*?)</li>', page, re.S):
        url = _decode(link)
        if url:
            out.append((re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', '', name))).strip(' ⭐') or 'Server',
                        'https:' + url if url.startswith('//') else url))
    return out


def _download_links(page):
    """روابط التحميل من go.php?u=<base64>."""
    out = []
    block = page[page.find('class="downloads"'):] if 'class="downloads"' in page else ''
    for href in re.findall(r'<a\s[^>]*?href="([^"]*go\.php\?[^"]+)"', block):
        u = parse_qs(urlsplit(unescape(href)).query).get('u', [''])[0]
        try:
            url = base64.b64decode(u + '=' * (-len(u) % 4)).decode('utf-8', 'ignore').strip()
        except Exception:
            continue
        if url.startswith(('http://', 'https://')):
            out.append(url)
    return out


def _fid(spec):
    path = urlsplit(spec.split('$$')[0]).path.rstrip('/').rsplit('/', 1)[-1]
    return re.sub(r'(?:embed-)?([\w-]+)(?:\.html)?$', r'\1', path)


def _labeled(found, prefix, host, name, skip=()):
    """mirrors -> سيرفرات. المحجوب (ملفات مدفوعة) بيتشال، والمكرر (نفس الهوست + نفس الملف) بيتشال."""
    out, seen = [], set(skip)
    for q, d, u in found:
        key = (d.lower(), _fid(u))
        if megamax.is_locker(d, u) or key in seen:
            continue
        seen.add(key)
        out.append(('%s%s - %s' % (prefix, q or name, d), 'tkmirror', '%s$$https://%s/' % (u, host)))
    return out


def _collect(p):
    """كل السيرفرات: ([(label, 'tkmirror', 'رابط$$ريفرر')], mv). None لو مفيش سيرفرات."""
    sUrl = p.require('sUrl')
    page = _get(sUrl, referer=URL_MAIN)
    mv = meta.carry(p, page=sUrl)
    host = urlsplit(sUrl).netloc
    servers = []
    for name, link in _server_links(page):
        if megamax.is_megamax(link):
            servers += _labeled(megamax.mirrors(link, referer=sUrl), '', urlsplit(link).netloc, name)
        else:
            servers += hosters.keep([(name, 'tkmirror', '%s$$%s' % (link, sUrl))])
    seen = {(l.split(' - ')[-1].lower(), _fid(s)) for l, k, s in servers}
    for link in _download_links(page):
        if megamax.is_megamax_download(link):
            servers += _labeled(megamax.downloads(link, referer=sUrl), '[DL] ', urlsplit(link).netloc, 'Download', skip=seen)
        elif not megamax.is_locker('', link):
            servers.append(('[DL] ' + urlsplit(link).netloc, 'tkmirror', '%s$$https://%s/' % (link, host)))
    if not servers:
        kodi.log_error('tuktukcinema hosts: no servers on %s (page %d bytes)' % (sUrl, len(page)))
        return None, mv
    kodi.log('tuktukcinema hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    """mirror -> المحللات (V3 ثم ResolveURL ثم محلل V3 العام). مرة ثانية بـReferer صفحة الموقع."""
    url, _, referer = spec.partition('$$')
    kodi.log('tuktukcinema: mirror -> %s' % urlsplit(url).netloc)
    stream = resolve.resolve_stream(url, quiet=True)
    if stream:
        return stream
    kodi.log('tuktukcinema: retry %s with the embedding page as Referer' % urlsplit(url).netloc)
    return resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else ''


playback.STREAMERS['tkmirror'] = _stream_mirror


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
    """اختيار السيرفر وقت التشغيل: dialog أو auto."""
    servers, mv = _collect(p)
    if not servers:
        kodi.log_error('tuktukcinema pick: no servers')
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play(servers, dict(mv, site=SITE), p.get('mode') or playback.mode())
