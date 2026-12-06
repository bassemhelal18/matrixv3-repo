# -*- coding: utf-8 -*-
"""faselhd.py - موقع FaselHD (النطاق الحالي: www.faselhd.cc).
Same interface as arabseed.py: menu / list / search / seasons / episodes /
hosts / pick. Written fresh for V3 from the live site (Nov 27, 2026).

How FaselHD is laid out (live):
  - listing: <div class="postDiv"><a href=URL><img data-src=POSTER alt=TITLE>
    pages: .../movies/page/N  (next = a page-link with a single arrow)
  - series page: seasons in #seasonList (onclick -> season page),
    episodes in #epAll (links to /episodes/, /asian-episodes/ or /anime-episodes/)
  - movie / episode page: server tabs  player_iframe.location.href = PLAYER_URL
    each PLAYER_URL is a small page whose script hides the stream list;
    faselhd_player.py reads it (no JavaScript is executed).
  - Cloudflare may challenge a non-browser client. We do NOT try to get
    around it: we log it clearly and tell the user (string 30166).
Everything is parsed by the page's structure, not by fixed values.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, unquote, urljoin, urlsplit

from resources.lib import http, icons, items, kodi, meta, params, playback, resume, router, upnext, sitecfg
from resources.lib.sites import faselhd_player

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'faselhd'
DOMAIN = sitecfg.domain('faselhd')
URL_MAIN = 'https://' + DOMAIN + '/'

# الأقسام - من قايمة الموقع الحي ٢٧ نوفمبر ٢٠٢٦
SECTIONS = [
    (30156, 'most_recent'),    # المضاف حديثاً
    (30157, 'movies'),         # أفلام أجنبي
    (30158, 'dubbed-movies'),  # أفلام مدبلجة
    (30159, 'hindi'),          # أفلام هندي
    (30160, 'asian-movies'),   # أفلام آسيوي
    (30161, 'anime-movies'),   # أفلام أنمي
    (30162, 'series'),         # مسلسلات أجنبي
    (30163, 'asian-series'),   # مسلسلات آسيوي
    (30164, 'tvshows'),        # برامج
    (30165, 'anime'),          # أنمي
]
SERIES_PATHS = ('series', 'seasons', 'episodes', 'asian-series', 'asian-episodes', 'tvshows', 'anime', 'anime-episodes')
# رابط حلقة: /episodes/ و /asian-episodes/ و /anime-episodes/ (قبل كده /episodes/ بس -> الأنمي والآسيوي 0 حلقات)
EPISODE_URL = re.compile(r'/(?:asian-|anime-)?episodes/')

# طلب عادي بهيدرز متصفح (UA حديث + Accept + لغة + gzip) وكوكيز الموقع بتتحفظ بين الفتحات.
# ده شكل طلب عادي مش حل تحدي: لو الموقع طلب تحقق هنسجّله بس.
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0.0.0 Safari/537.36')
BROWSER_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'ar,en-US;q=0.9,en;q=0.8',
    'Accept-Encoding': 'gzip',
    'Upgrade-Insecure-Requests': '1',
}

JUNK_WORDS = ('مترجمة', 'مترجم', 'مدبلجة', 'مدبلج', 'فيلم', 'مسلسل', 'انمي', 'أنمي')


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _headers():
    """هيدرز الطلب (شكل متصفح عادي)."""
    return dict(BROWSER_HEADERS)


def _get(url, **kw):
    """يحمّل صفحة ويسجّل في اللوج هل Cloudflare رفض الجهاز ده. '' لو فشل.
    الربط (لو الموقع طلب فحص) بيتعرض جوه http.fetch."""
    try:
        html = http.fetch(url, headers=_headers(), cookies=SITE, **kw)
    except http.FetchError as e:
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.log_error('faselhd: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
            kodi.notify_error(kodi.t(30166))
        else:
            kodi.log_error('faselhd: request failed (%s)' % e)
        return ''
    if 'Just a moment' in html[:3000] or 'cf-chl' in html[:6000]:
        kodi.log_error('faselhd: Cloudflare challenge page (HTTP 200) for %s' % url)
        kodi.notify_error(kodi.t(30166))
        return ''
    kodi.log('faselhd: OK %d bytes %s' % (len(html), url))
    return html


def _clean_title(name):
    """يشيل كلام الموقع الزيادة من العنوان ويطلع السنة."""
    name = unescape(name)
    for w in JUNK_WORDS:
        name = name.replace(w, '')
    name = name.split('الموسم')[0].split('الحلقة')[0].strip()
    year = ''
    m = re.search(r'(?<!\d)((?:19|20)\d{2})\b', name)
    if m:
        year = m.group(1)
        name = name.replace(year, '').strip()
    return re.sub(r'\s+', ' ', name), year


def _is_series(url, alt):
    first = urlsplit(url).path.strip('/').split('/')[0]
    if first in SERIES_PATHS:
        return True
    text = unquote(url) + ' ' + alt
    return 'مسلسل' in text or 'الحلقة' in text


def _parse_cards(html):
    """كل كارت لوحده: (رابط، بوستر، اسم). الكروت المكررة (carousel) بتتشال بالرابط."""
    out, seen = [], set()
    for block in re.split(r'<div\s+class="postDiv[^"]*"\s*>', html)[1:]:
        href = re.search(r'<a\s[^>]*?href=["\']([^"\']+)["\']', block)
        img = re.search(r'<img\b[^>]*>', block)
        if not href or not img:
            continue
        tag = img.group(0)
        poster = re.search(r'\sdata-src=["\']([^"\']+)["\']', tag) or re.search(r'\ssrc=["\']([^"\']+)["\']', tag)
        alt = re.search(r'\salt=["\']([^"\']*)["\']', tag)
        url = urljoin(URL_MAIN, unescape(href.group(1)))
        if url in seen or not alt:
            continue
        seen.add(url)
        out.append((url, poster.group(1) if poster else '', unescape(alt.group(1))))
    return out


def _next_page(html):
    """رابط الصفحة التالية: لينك صفحات نصه سهم واحد (›)."""
    for tag, text in re.findall(r'(<a\b[^>]*>)\s*([^<]{0,12})</a>', html):
        if 'page' in tag and text.strip() in ('›', '&rsaquo;', '&#8250;'):
            m = re.search(r'href=["\']([^"\']+)["\']', tag)
            if m:
                return urljoin(URL_MAIN, unescape(m.group(1)))
    return ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path),
                       icon=icons.for_string(sid)) for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['search'] = text
    listing(p)


def _search_html(text):
    """بحث الموقع: POST للـ live search (مجرّب في V2 إنه بيعدّي أحياناً) وإلا ?s= العادي.
    أول واحد يرجّع كروت هو اللي بنستعمله، واللوج بيقول أنهي."""
    html = _get(URL_MAIN + 'wp-admin/admin-ajax.php', post={'action': 'dtc_live', 'trsearch': text},
                referer=URL_MAIN, ajax=True)
    if _parse_cards(html):
        kodi.log('faselhd search: live-search answered')
        return html
    html = _get(URL_MAIN + '?s=' + quote(text), referer=URL_MAIN)
    kodi.log('faselhd search: ?s= %s' % ('answered' if _parse_cards(html) else 'gave nothing'))
    return html


@route(SITE, 'list')
def listing(p):
    wanted = p.get('search', '')
    if wanted:
        html = _search_html(wanted)
    else:
        sUrl = p.require('sUrl')
        html = _get(sUrl, referer=URL_MAIN, cache_minutes=60)
    found = _parse_cards(html)
    if not found:
        if html:
            kodi.notify('MatrixV3', kodi.t(30054))  # مفيش نتايج
        items.directory([])
        return
    cleaned = [(u, pst, a) + _clean_title(a) for u, pst, a in found]
    if wanted and any(wanted.casefold() in c[3].casefold() for c in cleaned):
        cleaned = [c for c in cleaned if wanted.casefold() in c[3].casefold()]  # لو مفيش تطابق نسيب نتيجة الموقع
    rows, seen = [], set()
    for url, poster, alt, title, year in cleaned:
        series = _is_series(url, alt)
        key = (title.casefold(), '' if series else year)
        if key in seen:
            continue
        seen.add(key)
        action, folder = ('seasons', True) if series else playback.row_target()
        rows.append(items.Item(
            title, _item_url(action, sUrl=url, sName=title, sThumbnail=poster, year=year,
                             mt='tvshow' if series else 'movie'),
            poster=poster, year=year, mediatype='tvshow' if series else 'movie', is_folder=folder))
    meta.add_tmdb(rows)
    nxt = '' if wanted else _next_page(html)
    if nxt:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt), icon=icons.media('next')))  # الصفحة التالية
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


# ---------- المواسم والحلقات ----------

def _digits(text, default=''):
    m = re.search(r'\d+', text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
    return m.group(0) if m else default


def _season_entries(sUrl, name):
    """[{season, sUrl}] مرتبة بالرقم. المواسم من #seasonList، ولو مفيش: الصفحة نفسها موسم واحد."""
    html = _get(sUrl, referer=URL_MAIN)
    out, nums = [], set()
    for url, label in re.findall(
            r'class="seasonDiv[^"]*"[^>]*?location\.href\s*=\s*[\'"]([^\'"]+)[\'"].*?<div class="title">\s*(.*?)\s*</div>',
            html, re.S):
        num = _digits(label) or _season_word(label)
        if num in nums:
            continue
        nums.add(num)
        out.append({'season': num, 'sUrl': urljoin(URL_MAIN, unescape(url))})
    if not out:
        title = re.search(r'<title>(.*?)</title>', html, re.S)
        num = _digits(_clean_season_part(title.group(1)) if title else '') or _season_word(title.group(1) if title else '')
        out.append({'season': num or '1', 'sUrl': sUrl})
    out.sort(key=lambda e: int(e['season'] or 0))
    return out


def _clean_season_part(title):
    """الجزء اللي بعد كلمة 'الموسم' في العنوان (علشان ما ناخدش أرقام الاسم أو السنة)."""
    return title.split('الموسم', 1)[1] if 'الموسم' in title else ''


def _season_word(text):
    """رقم الموسم لو مكتوب بالحروف (الأول، الثاني...). الجدول موجود في arabseed."""
    from resources.lib.sites import arabseed
    return arabseed._season_number(text) if 'الموسم' in text or any(w in text for w in arabseed.SEASON_WORDS) else '1'


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    name = p.get('sName', '')
    poster = p.get('sThumbnail', '')
    rows = []
    for e in _season_entries(sUrl, name):
        rows.append(items.Item('Season ' + e['season'],
                               _item_url('episodes', sUrl=e['sUrl'], sName=name, sThumbnail=poster,
                                         year=p.get('year', ''), season=e['season']),
                               poster=poster, season=e['season'], mediatype='season'))
    kodi.log('faselhd seasons: %d for %s' % (len(rows), name))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _fetch_episodes(sUrl):
    """[(رابط، رقم)] من #epAll في صفحة الموسم، مرتبة بالرقم."""
    html = _get(sUrl, referer=URL_MAIN)
    start = html.find('id="epAll"')
    # #epAll هو div فيه لينكات بس: نقف عند أول </div> (بعده حلقات 'مقترحة' مش من الموسم)
    block = html[start:html.find('</div>', start)] if start >= 0 else ''
    found, nums = [], set()
    for i, (url, label) in enumerate(re.findall(r'<a\b[^>]*?href=["\']([^"\']+)["\'][^>]*>\s*(.*?)\s*</a>', block, re.S), 1):
        if not EPISODE_URL.search(url):
            continue
        label = re.sub(r'<[^>]+>', '', label)
        num = _digits(label, str(i))
        if num in nums:
            continue
        nums.add(num)
        found.append((urljoin(URL_MAIN, unescape(url)), num))
    found.sort(key=lambda f: int(f[1]))
    return found


def _next_season_first(name, season, show_url):
    """أول حلقة في أقرب موسم بعد الحالي: (موسم، رقم، رابط، كل الحلقات) أو None."""
    for e in _season_entries(show_url, name):
        if int(e['season'] or 0) > int(season or 0):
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
    upnext.remember(SITE, name, season, [(n, u) for u, n in found])  # لـ Up Next
    upnext.remember_show(SITE, name, sUrl)
    rows = [items.Item('Episode ' + num,
                       _item_url(action, sUrl=url, sName=name, sThumbnail=poster, year=p.get('year', ''),
                                 mt='episode', season=season, episode=num),
                       poster=poster, season=season, episode=num, mediatype='episode', is_folder=folder)
            for url, num in found]
    kodi.log('faselhd episodes: %d for season %s of %s' % (len(rows), season, name))
    if not rows:
        kodi.log_error('faselhd episodes: 0 found on %s' % sUrl)
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:  # علامة اتشاف (محلي)
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    upnext.remember_tmdb(SITE, name, rows[0].tmdb_id if rows else '')
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _player_urls(page, page_url):
    """روابط صفحات المشغّل من صفحة الفيلم/الحلقة: tabs بتاعة player_iframe، وإلا الـ iframe نفسه."""
    urls = re.findall(r'player_iframe\.location\.href\s*=\s*[\'"]([^\'"]+)[\'"]', page)
    for tag in re.findall(r'<iframe\b[^>]*>', page, re.I):
        if 'player' in tag:
            m = re.search(r'(?:data-src|src)=["\']([^"\']+)["\']', tag)
            if m:
                urls.append(m.group(1))
    out = []
    for u in urls:
        u = urljoin(page_url, unescape(u.strip()))
        if urlsplit(u).scheme in ('http', 'https') and u != page_url and u not in out:
            out.append(u)
    return out


def _with_headers(stream, player_url):
    """رابط الستريم موقّع ومربوط بالـ Referer بتاع المشغّل (وبالـ IP بتاعك): Kodi لازم يبعتهم."""
    return stream + '|Referer=' + quote(player_url, safe='') + '&User-Agent=' + quote(UA, safe='')


def _collect(p):
    """كل الستريمات: ([(label, kind, link)], mv). None لو الصفحة ما فيهاش مشغّل."""
    sUrl = p.require('sUrl')
    page = _get(sUrl, referer=URL_MAIN)
    mv = meta.carry(p, page=sUrl)
    players = _player_urls(page, sUrl)
    if not players:
        kodi.log_error('faselhd hosts: no player on %s (page %d bytes)' % (sUrl, len(page)))
        return None, mv
    servers = []
    for n, player in enumerate(players, 1):
        html = _get(player, referer=sUrl)
        found = faselhd_player.streams(html, player) if html else []
        kodi.log('faselhd player %d: %d streams (%d bytes, script %s)' % (
            n, len(found), len(html), 'found' if '_0x' in html else 'not found'))
        for stream, label in found:
            servers.append(('FaselHD #%d - %s' % (n, label), 'direct', _with_headers(stream, player)))
    kodi.log('faselhd hosts: %d streams for %s' % (len(servers), sUrl))
    return servers, mv


playback.STREAMERS['direct'] = lambda url: url  # الرابط جاهز (فيه الهيدرز)


@route(SITE, 'hosts')
def hosts(p):
    """قايمة السيرفرات (وضع list)."""
    servers, mv = _collect(p)
    if not servers:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    full = meta.item_fields(meta.for_play(mv))
    rows = [items.Item(label, _item_url('direct', url=link, **mv), is_folder=False, **full)
            for label, kind, link in servers]
    items.directory(rows, content='videos')


@route(SITE, 'direct')
def direct(p):
    """سيرفر من القايمة: الرابط جاهز (m3u8 + هيدرز)، من غير ResolveURL."""
    playback.start(p.require('url'), p)


@route(SITE, 'pick')
def pick(p):
    """اختيار السيرفر وقت التشغيل: dialog أو auto."""
    servers, mv = _collect(p)
    if not servers:
        kodi.log_error('faselhd pick: no streams')
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play(servers, dict(mv, site=SITE), p.get('mode') or playback.mode())  # site لازم يوصل للـresume (من غيره بيتسجّل arabseed)
