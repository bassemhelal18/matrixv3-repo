# -*- coding: utf-8 -*-
"""arabseed.py - موقع Arabseed (النطاق الحالي: m.myseed.tv).
One site file on the clean interface:
  menu()     -> the site's own sections (verified live against m.myseed.tv)
  list()     -> one section's items (movies / series)
  search()   -> site search
  seasons()  -> series page -> seasons
  episodes() -> season -> episodes
  hosts()    -> watch page -> server list (quality + server AJAX chain)
  unchain()  -> action=play for the site's own /vids.php player
Parsing patterns ported from the verified dev module; the AJAX chain
(watch button -> csrf/psot_id -> get__quality__servers -> get__watch__server)
was traced live Nov 26, 2026.
"""
import json
import html as html_lib
import re
import sys
import time
from urllib.parse import quote, urljoin, urlsplit

from concurrent.futures import ThreadPoolExecutor

from resources.lib import http, icons, items, kodi, logsafe, meta, params, playback, resume, router, tmdb, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'arabseed'
DOMAIN = sitecfg.domain('arabseed')
URL_MAIN = 'https://' + DOMAIN + '/'

# الأقسام - اتجرّبت على الموقع الحي ٢٦ نوفمبر ٢٠٢٦
SECTIONS = [
    (30010, 'category/foreign-movies/'),          # أفلام أجنبية
    (30011, 'category/arabic-movies/'),           # أفلام عربية
    (30012, 'category/netflix/netflix-movies/'),  # أفلام نتفليكس
    (30013, 'category/asian-movies/'),            # أفلام آسيوية
    (30014, 'category/turkish-movies/'),          # أفلام تركية
    (30015, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d9%83%d9%84%d8%a7%d8%b3%d9%8a%d9%83%d9%8a%d9%87/'),  # كلاسيكية
    (30016, 'category/animation-movies/'),        # أنيميشن
    (30017, 'category/dubbed-movies/'),           # مدبلجة
    (30018, 'category/indian-movies/'),           # هندية
    (30019, 'movies/'),                           # كل الأفلام
    (30020, 'category/foreign-series/'),          # مسلسلات أجنبية
    (30021, 'category/arabic-series/'),           # مسلسلات عربية
    (30022, 'category/netflix/netflix-series/'),  # مسلسلات نتفليكس
    (30023, 'category/turkish-series/'),          # تركية
    (30024, 'category/cartoon-series/'),          # كرتون
    (30025, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d9%83%d9%88%d8%b1%d9%8a%d9%87/'),  # كورية
    (30026, 'category/dubbed-series/'),           # مدبلجة
    (30027, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d9%85%d8%b5%d8%b1%d9%8a%d9%87/'),  # مصرية
    (30028, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d9%87%d9%86%d8%af%d9%8a%d8%a9/'),  # هندية
    (30029, 'category/wwe-shows/'),               # مصارعة
    (30030, 'category/%d8%a8%d8%b1%d8%a7%d9%85%d8%ac-%d8%aa%d9%84%d9%81%d8%b2%d9%8a%d9%88%d9%86%d9%8a%d8%a9/'),  # برامج
    (30031, 'category/%d9%85%d8%b3%d8%b1%d8%ad%d9%8a%d8%a7%d8%aa-%d8%b9%d8%b1%d8%a8%d9%8a/'),  # مسرحيات
    (30032, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%b1%d9%85%d8%b6%d8%a7%d9%86/ramadan-series-2026/'),  # رمضان
]
URL_SEARCH = URL_MAIN + 'find/?word=%s&type='

# أرقام المواسم بالعربي -> رقم
SEASON_WORDS = {
    'الحادي و الثلاثون': 31, 'الثلاثون': 30, 'التاسع و العشرون': 29,
    'الثامن و العشرون': 28, 'السابع و العشرون': 27, 'السادس و العشرون': 26,
    'الخامس و العشرون': 25, 'الرابع و العشرون': 24, 'الرابع والعشرون': 24,
    'الثالث و العشرون': 23, 'الثاني و العشرون': 22, 'الحادي و العشرون': 21,
    'العشرون': 20, 'التاسع عشر': 19, 'الثامن عشر': 18, 'السابع عشر': 17,
    'السادس عشر': 16, 'الخامس عشر': 15, 'الرابع عشر': 14, 'الثالث عشر': 13,
    'الثاني عشر': 12, 'الحادي عشر': 11, 'العاشر': 10, 'التاسع': 9,
    'الثامن': 8, 'السابع': 7, 'السادس': 6, 'الموسم الخامس': 5, 'الخامس': 5,
    'الرابع': 4, 'الثالث': 3, 'الثاني': 2, 'الثانى': 2, 'الاول': 1,
}


_EN_SERIES = re.compile(r'\b(?:series|season\s*\d+)\b', re.I)  # كلمات المسلسل بالإنجليزي


def _year_in(year, names):
    """True لو السنة دي جزء من اسم TMDb نفسه (زي Blade Runner 2099)."""
    return any(re.search(r'(?<!\d)%s(?!\d)' % year, n) for n in names)


def _clean_title(name, keep=()):
    """يشيل كلام الموقع الزيادة من العنوان ويطلع السنة.
    السنة بتتشال إلا لو هي جزء من اسم TMDb في keep (Blade Runner 2099 تفضل زي ما هي)."""
    for w in ('مترجمة', 'مترجم', 'فيلم', 'مسلسل', 'مشاهدة'):
        name = name.replace(w, '')
    name = name.split('الموسم')[0].split('الحلقة')[0]
    name = re.sub(r'[\s\-–—:|,]*$', '', _EN_SERIES.sub(' ', name)).strip()
    year = ''
    m = re.search(r'(?<!\d)((?:19|20)\d{2})\b', name)
    if m and not _year_in(m.group(1), keep):
        year = m.group(1)
        name = re.sub(r'\(\s*\)', '', name.replace(year, '')).strip()
    return name, year


def _season_number(text):
    text = text.replace('مترجم', '').replace('مترجمة', '')
    for word, num in SEASON_WORDS.items():
        text = text.replace(word, str(num))
    text = text.replace('الموسم', '').strip()
    m = re.search(r'\d+', text)
    return m.group(0) if m else '1'


_AR_DIGITS = str.maketrans('٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789')
# كل كارت حلقة: الرابط، وبعده علامة الحلقة. الـ (?!<a) بتمنع إن الكارت يسرق رقم الكارت اللي بعده.
_EPI_CARD = re.compile(r'<a href="([^"]+)"[^>]*>(?:(?!<a[\s>])[\s\S])*?class="epi__num">((?:(?!<a[\s>])[\s\S])*?)</', re.S)


def _episode_number(label):
    """رقم الحلقة من علامتها: 'الحلقة 2' و'Episode 2' و'EP 2' و'2' كلهم 2، والأرقام العربي تتحول لـ 0-9.
    لو مفيش رقم خالص بنسيب الكلام زي ما هو (من غير كلمة الحلقة)."""
    text = html_lib.unescape(re.sub(r'<[^>]+>', ' ', label)).translate(_AR_DIGITS)
    text = ' '.join(text.split())
    m = re.search(r'\d+', text)
    if m:
        return m.group(0)
    return re.sub(r'الحلقة|حلقة|\b(?:episode|eps?)\b', '', text, flags=re.I).strip()


def _episode_links(block):
    """(رابط، رقم الحلقة) من قايمة الحلقات، لكل كارت بتاعه. القالب العربي فيه مسافات وأسطر
    بين كلمة الحلقة والرقم، والقالب الإنجليزي (Episode 2 / EP 2) بيتقري بنفس الطريقة."""
    return [(url, _episode_number(label)) for url, label in _EPI_CARD.findall(block)]


def _single_season_number(page_url, title, name):
    """رقم الموسم لمسلسل من غير قايمة مواسم: من الرابط (-s2-eps)، وإلا من 'الموسم'."""
    m = re.search(r'-s(\d+)-eps', page_url)
    if m:
        return m.group(1)
    t = title.replace(name, '')
    if 'الموسم' in t:
        return _season_number(t.split('الحلقة')[0])
    return '1'


def _site_plot(page):
    """وصف الحلقة/الفيلم من صفحة الموقع (og:description) بدون كلام الإعلان."""
    m = re.search(r'<meta (?:property|name)="og:description" content="([^"]*)"', page)
    text = html_lib.unescape(m.group(1)) if m else ''
    text = re.sub(r'^مشاهدة وتحميل[^،]*?بجودة عالية[،,]?\s*(حيث\s*)?', '', text).strip()
    return text[:300]


def _is_series(name):
    return 'مسلسل' in name or 'الحلقة' in name or bool(_EN_SERIES.search(name))


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path),
                       icon=icons.for_string(sid))
            for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['sUrl'] = URL_SEARCH % quote(text)
    p._d['search'] = text
    listing(p)


def _parse_cards(html):
    """كل كارت لوحده: (رابط، بوستر، اسم). الكارت الأول عنده src مش data-src،
    فالـ regex الواحد الطويل كان بيسرق بوستر واسم الكارت اللي بعده."""
    out = []
    for block in html.split('<div class="item__contents')[1:]:
        block = block.split('</li>')[0]
        href = re.search(r'<a href="([^"]+)"', block)
        img = re.search(r'\sdata-src="([^"]+)"', block) or \
            re.search(r'<img[^>]*?\ssrc="([^"]+)"', block)
        alt = re.search(r'\salt="([^"]*)"', block)
        if href and alt:
            out.append((href.group(1), img.group(1) if img else '', alt.group(1)))
    return out


@route(SITE, 'list')
def listing(p):
    sUrl = p.require('sUrl')
    wanted = p.get('search', '')
    html = http.fetch(sUrl, referer=sUrl, cache_minutes=60)
    found = _parse_cards(html)
    if not found:
        kodi.notify('MatrixV3', kodi.t(30054))  # مفيش نتايج
        items.directory([])
        return
    kodi.trace('arabseed list: search=%r cards=%d bytes=%d' % (wanted, len(found), len(html)))
    rows, seen = [], set()
    for url, poster, name in found:
        series = _is_series(name)
        title, year = _clean_title(name, keep=(wanted,) if wanted else ())
        if wanted and wanted.casefold() not in title.casefold():
            kodi.trace('arabseed card: %r title=%r REJECTED (search word not in title)' % (name, title))
            continue
        if title in seen:
            kodi.trace('arabseed card: %r title=%r REJECTED (duplicate title)' % (name, title))
            continue
        seen.add(title)
        kodi.trace('arabseed card: %r title=%r year=%s series=%s KEPT url=%s' % (
            name, title, year or '-', series, logsafe.host_of(url) + urlsplit(url).path))
        action, folder = ('seasons', True) if series else playback.row_target()
        rows.append(items.Item(
            title, _item_url(action, sUrl=url, sName=title, sThumbnail=poster, year=year,
                             mt='tvshow' if series else 'movie'),
            poster=poster, year=year,
            mediatype='tvshow' if series else 'movie', is_folder=folder))
    meta.add_tmdb(rows)
    nxt = re.search(r'<a class="next page-numbers" href="(.*?)"', html)
    if nxt and not wanted:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt.group(1)), icon=icons.media('next')))  # الصفحة التالية
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


def _season_entries(sUrl, name):
    """مواسم المسلسل: [{season, dataterm, csrf, sUrl}] مرتبة بالرقم."""
    html = http.fetch(sUrl, referer=sUrl)
    csrf = _find(r'''['"]csrf__token['"]\s*:\s*['"](.*?)["']''', html)
    out, seen_nums = [], set()
    for dataterm, label in re.findall(r'data-term="(.*?)".*?<span>(.*?)</span>', html, re.S):
        num = _season_number(label)
        if num in seen_nums:  # نفس الموسم مرتين
            continue
        seen_nums.add(num)
        out.append({'season': num, 'dataterm': dataterm, 'csrf': csrf, 'sUrl': sUrl})
    if not out:
        # صفحة فيها حلقات على طول من غير مواسم
        m = re.search(r'<link rel="canonical" href="(.*?)".*?<title>(.*?)</title>', html, re.S)
        num = _single_season_number(m.group(1), m.group(2), name) if m else '1'
        out.append({'season': num, 'dataterm': '', 'csrf': '', 'sUrl': (m.group(1).strip() if m else sUrl)})
    out.sort(key=lambda e: int(e['season'] or 0))
    return out


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    name = p.get('sName', '')
    poster = p.get('sThumbnail', '')
    rows = []
    for e in _season_entries(sUrl, name):
        kw = dict(sUrl=e['sUrl'], sName=name, sThumbnail=poster, year=p.get('year', ''), season=e['season'])
        if e['dataterm']:
            kw.update(dataterm=e['dataterm'], csrf=e['csrf'])
        rows.append(items.Item('Season ' + e['season'], _item_url('episodes', **kw),
                               poster=poster, season=e['season'], mediatype='season'))
    rows.sort(key=lambda r: int(r.season or 0))
    kodi.log('arabseed seasons: %d for %s' % (len(rows), name))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _next_season_first(name, season, show_url):
    """أول حلقة في أقرب موسم بعد الحالي وفيه حلقات: (موسم، رقم، رابط، كل الحلقات) أو None."""
    for e in _season_entries(show_url, name):
        if int(e['season'] or 0) > int(season or 0):
            found = _fetch_episodes(e['sUrl'], e['dataterm'], e['csrf'])
            if found:
                pairs = [(n.strip(), u) for u, n in found]
                return e['season'], pairs[0][0], pairs[0][1], pairs
    return None


upnext.NEXT_SEASON[SITE] = _next_season_first


def _fetch_episodes(sUrl, dataterm, csrf):
    """[(رابط، رقم)] لموسم واحد، مرتبة بالرقم."""
    found = []
    if dataterm:
        for attempt in (1, 2):
            raw = http.fetch(URL_MAIN + 'season__episodes/', mobile=True,
                             referer=quote(sUrl, '%/:?=&!+'), ajax=True,
                             post={'season_id': dataterm, 'csrf_token': csrf})
            try:
                html = json.loads(raw).get('html', '')
            except (ValueError, AttributeError):
                html = ''
            found = _episode_links(html)
            if found or attempt == 2:
                break
            # التوكن ممكن يكون انتهى: هات واحد جديد من صفحة المسلسل وجرب تاني
            kodi.log_error('arabseed episodes: empty answer for season %s, refreshing csrf' % dataterm)
            csrf = _find(r'''['"]csrf__token['"]\s*:\s*['"](.*?)["']''', http.fetch(sUrl, referer=sUrl))
    else:
        html = http.fetch(sUrl, referer=sUrl)
        block = re.search(r'<ul class="episodes__list boxs__wrapper d__flex flex__wrap">(.*?)<div class="break__line"></div>', html, re.S)
        found = _episode_links(block.group(1) if block else '')
        if not found:
            kodi.log_error('arabseed episodes: no episode links (block=%s, page %d bytes)' % (bool(block), len(html)))
    found = sorted(found, key=lambda f: int(f[1].strip()) if f[1].strip().isdigit() else 0)
    _trace_episode_cards(sUrl, dataterm, found)
    return found


def _trace_episode_cards(sUrl, dataterm, found):
    """سطر لكل حلقة: العنوان الخام اللي جه من الكارت، والرقم اللي اتقري منه (تتبع بس)."""
    kodi.trace('arabseed episodes: season_key=%s cards=%d on %s' % (dataterm or 'page', len(found), logsafe.host_of(sUrl)))
    for url, num in found:
        kodi.trace('arabseed episode: number=%r url=%s' % (num, logsafe.host_of(url) + urlsplit(url).path))


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    poster = p.get('sThumbnail', '')
    season = p.get('season', '1')
    name = p.get('sName', '')
    found = _fetch_episodes(sUrl, p.get('dataterm', ''), p.get('csrf', ''))
    action, folder = playback.row_target()
    rows = []
    upnext.remember(SITE, name, season, [(n.strip(), u) for u, n in found])  # لـ Up Next
    if p.get('dataterm'):
        upnext.remember_show(SITE, name, sUrl)
    for url, num in found:
        rows.append(items.Item(
            'Episode ' + num.strip(),
            _item_url(action, sUrl=url, sName=name, sThumbnail=poster, year=p.get('year', ''),
                      mt='episode', season=season, episode=num.strip()),
            poster=poster, season=season, episode=num.strip(), mediatype='episode',
            is_folder=folder))
    kodi.log('arabseed episodes: %d for season %s of %s' % (len(rows), season, name))
    if not rows:
        kodi.log_error('arabseed episodes: 0 found (dataterm=%s) on %s' % (dataterm, sUrl))
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:  # علامة اتشاف (محلي)
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)  # شريط تقدم للي لسه في النص
    upnext.remember_tmdb(SITE, name, rows[0].tmdb_id if rows else '')
    items.directory(rows, content='episodes')


def _collect(p):
    """كل السيرفرات: ([(label, kind, link)], mv). kind = play | unchain.
    صفحة المشاهدة -> جودات -> سيرفرات -> روابط. None لو مفيش زرار مشاهدة."""
    sUrl = p.require('sUrl')
    page = http.fetch(sUrl, referer=sUrl)
    watch = _find(r'<a href="([^<]+)" class="btton watch__btn">', page)
    if not watch:
        kodi.log_error('arabseed hosts: no watch button on %s (page %d bytes)' % (sUrl, len(page)))
        return None, {}
    kodi.trace('arabseed hosts: watch page on %s' % logsafe.host_of(watch))
    watch_page = http.fetch(watch, mobile=True, referer=URL_MAIN)
    token = _find(r'''['"]csrf__token['"]\s*:\s*['"](.*?)["']''', watch_page)
    post_id = _find(r'''['"]psot_id['"]\s*:\s*['"](.*?)["']''', watch_page)
    kodi.trace('arabseed hosts: token=%s post_id=%s bytes=%d' % (bool(token), post_id or 'missing', len(watch_page)))
    mv = meta.carry(p, splot=_site_plot(page), page=sUrl)  # العنوان الحقيقي + وصف الموقع (آخر احتياطي)
    servers = []
    if not (token and post_id):
        kodi.log_error('arabseed hosts: token/post_id missing on %s (page %d bytes)' % (watch, len(watch_page)))
    else:
        block = re.search(r'class="qualities__list">(.*?)</ul>', watch_page, re.S)
        qualities = re.findall(r'<div class="qu">(.+?)<', block.group(1) if block else '')
        kodi.trace('arabseed hosts: qualities=%s' % qualities)
        for qual in qualities:
            raw = http.fetch(URL_MAIN + 'get__quality__servers/', mobile=True,
                             referer=watch, ajax=True,
                             post={'quality': qual, 'post_id': post_id, 'csrf_token': token})
            for link, quality in _server_links(raw, watch, token, post_id):
                if 'youtube' in link:
                    kodi.trace('arabseed server: quality=%s host=%s SKIPPED (youtube)' % (quality, logsafe.host_of(link)))
                    continue
                kodi.trace('arabseed server: quality=%s host=%s path=%s' % (
                    quality, logsafe.host_of(link), urlsplit(link).path[:60]))
                host = urlsplit(link).netloc
                name = 'Arabseed' if 'Gamezone' in host else host
                if urlsplit(link).path == '/vids.php' and host == urlsplit(URL_MAIN).netloc:
                    servers.append(('Arabseed - %s' % quality, 'unchain', link))  # مشغل الموقع الداخلي
                else:
                    servers.append(('%s - %s' % (name, quality), 'play', link))
    kodi.log('arabseed hosts: %d servers for %s' % (len(servers), sUrl))
    kodi.trace('arabseed hosts: list=%s' % [(lab, kind, logsafe.host_of(u)) for lab, kind, u in servers])
    return servers, mv


@route(SITE, 'hosts')
def hosts(p):
    """قايمة السيرفرات (وضع list)."""
    servers, mv = _collect(p)
    if servers is None:
        kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    full = meta.item_fields(meta.for_play(mv))
    rows = []
    for label, kind, link in servers:
        target = _item_url('unchain', sUrl=link, **mv) if kind == 'unchain' else _item_url('play', url=link, **mv)
        rows.append(items.Item(label, target, is_folder=False, **full))
    if not rows:
        kodi.notify('MatrixV3', kodi.t(30054))
    items.directory(rows, content='videos')


def _norm(text, keep=()):
    """للمقارنة: حروف وأرقام بس، من غير مسافات أو علامات (All's Fair == Alls Fair)."""
    return re.sub(r'[\W_]+', '', _clean_title(text, keep)[0]).casefold()


def _match_card(cards, names, series):
    """أول كارت اسمه بيساوي أي اسم من TMDb، ونوعه (مسلسل/فيلم) صح. وإلا None."""
    wanted = [n for n in (_norm(x, names) for x in names) if n]
    for url, poster, name in cards:
        is_series = _is_series(name)
        key = _norm(name, names)
        if is_series != series:
            kodi.trace('arabseed card: %r REJECTED (type: card series=%s, wanted series=%s)' % (name, is_series, series))
            continue
        if key not in wanted:
            kodi.trace('arabseed card: %r REJECTED (name %r not one of %s)' % (name, key, wanted))
            continue
        kodi.trace('arabseed card: %r MATCHED (name %r)' % (name, key))
        return url, poster, _clean_title(name, names)
    return None


def _ms(t0):
    return int((time.time() - t0) * 1000)


def _search_terms(names):
    """كلمات البحث: الاسم زي ما هو، من غير apostrophe (All's -> Alls)، وعلامات -> مسافة.
    الموقع بيسمّي All's Fair 'Alls Fair' فالبحث بالاسم الأصلي ممكن مايرجّعش حاجة."""
    out = []
    for n in names:
        plain = re.sub(r"['\u2019\u2018`]", '', n)
        spaced = re.sub(r'[^\w]+', ' ', n).strip()
        for v in (n, plain, spaced):
            if v and v not in out:
                out.append(v)
    return out


@route(SITE, 'tmdbplay')
def tmdbplay(p):
    """نقطة دخول TMDb Helper: tmdb_id (+ season/episode) -> بحث في الموقع -> تشغيل.
    ملف player بتاع TMDb Helper بيندهها (tmdbhelper.install)."""
    series = p.get('type') == 'tv'
    names = tmdb.names(p.require('tmdb_id'), 'tv' if series else 'movie')
    t0 = time.time()
    kodi.trace('arabseed tmdbplay: names=%s type=%s tmdb_id=%s' % (
        names, 'series' if series else 'movie', p.get('tmdb_id', '-')))
    hit = None
    for n in _search_terms(names):
        kodi.trace('arabseed search term=%r url=%s' % (n, URL_SEARCH % quote(n)))
        try:
            page = http.fetch(URL_SEARCH % quote(n), referer=URL_MAIN)
        except http.FetchError as e:
            kodi.trace('arabseed search FAILED term=%r reason=%s ms=%d' % (n, e.reason, _ms(t0)))
            raise
        cards = _parse_cards(page)
        kodi.trace('arabseed search term=%r cards=%d bytes=%d ms=%d' % (n, len(cards), len(page), _ms(t0)))
        if not cards:
            kodi.trace('arabseed search empty, body=%s' % logsafe.snippet(page, 200))
        hit = _match_card(cards, names, series)
        if hit:
            break
    kodi.trace('arabseed tmdbplay: match=%s ms=%d' % (hit[2][0] if hit else 'none', _ms(t0)))
    if not hit:
        kodi.log_error('arabseed tmdbplay: no match for %s' % names)
        kodi.notify_error(kodi.t(30135))
        items.fail_resolved()
        return
    url, poster, (title, year) = hit
    q = dict(site=SITE, action='pick', sName=title, sThumbnail=poster, year=year,
             mode=p.get('mode') or (playback.mode() if playback.mode() != 'list' else 'auto'))
    if series:
        season, episode = p.get('season', '1'), p.get('episode', '1')
        entry = next((e for e in _season_entries(url, title) if e['season'] == str(season)), None)
        found = _fetch_episodes(entry['sUrl'], entry['dataterm'], entry['csrf']) if entry else []
        upnext.remember(SITE, title, season, [(n.strip(), u) for u, n in found])
        upnext.remember_tmdb(SITE, title, p.get('tmdb_id'))
        upnext.remember_show(SITE, title, url)
        link = next((u for u, n in found if n.strip() == str(episode)), '')
        if not link:
            kodi.log_error('arabseed tmdbplay: %s S%sE%s not on the site' % (title, season, episode))
            kodi.notify_error(kodi.t(30053))
            items.fail_resolved()
            return
        q.update(sUrl=link, mt='episode', season=str(season), episode=str(episode))
    else:
        q.update(sUrl=url, mt='movie')
    if p.get('tmdb_id'):
        q['tmdb_id'] = str(p.get('tmdb_id'))
    pick(params.Params(params.build_url('', **q)))


@route(SITE, 'pick')
def pick(p):
    """اختيار السيرفر وقت التشغيل: dialog أو auto (من الإعداد أو من الرابط mode=)."""
    servers, mv = _collect(p)
    if not servers:
        kodi.log_error('arabseed pick: no servers')
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play(servers, mv, p.get('mode') or playback.mode())


def _stream_unchain(sUrl):
    """سلسلة المشغل الداخلي /vids.php -> player-gateway -> mp4 مباشر ('' لو فشل)."""
    if urlsplit(sUrl).netloc == urlsplit(URL_MAIN).netloc and urlsplit(sUrl).path == '/vids.php':
        page = http.fetch(sUrl, mobile=True, referer=URL_MAIN)
        frame = re.search(r'<iframe[^>]+src="([^"]+)"', page)
        kodi.trace('arabseed unchain: frame found=%s' % bool(frame))
        if frame:
            gateway = urljoin(sUrl, _unescape(frame.group(1)))
            kodi.trace('arabseed unchain: gateway host=%s' % logsafe.host_of(gateway))
            if urlsplit(gateway).netloc == 'd.myseed.tv':
                page2 = http.fetch(gateway, mobile=True, referer=URL_MAIN)
                src = re.search(r'<video[^>]*>.*?<source[^>]+src="([^"]+)"', page2, re.S)
                kodi.trace('arabseed unchain: video source found=%s' % bool(src))
                if src and src.group(1).startswith('https'):
                    return src.group(1) + '|Referer=' + quote(gateway, safe='') + \
                        '&User-Agent=' + quote(http.IOS_UA, safe='')
    return ''


playback.STREAMERS['unchain'] = _stream_unchain


def _server_links(raw, referer, token, post_id):
    """JSON فيه html سيرفرات -> POST لكل سيرفر -> رابط مباشر."""
    try:
        html = json.loads(raw).get('html', '')
    except (ValueError, TypeError, AttributeError):
        return []
    out = []
    for server, qual in re.findall(r'''data-server=['"]([^"']+)['"].*?qu=['"]([^"']+)['"]''', html, re.S):
        raw2 = http.fetch(URL_MAIN + 'get__watch__server/', mobile=True,
                          referer=quote(referer, '%/:?=&'), ajax=True,
                          post={'quality': qual, 'server': server,
                                'csrf_token': token, 'post_id': post_id})
        try:
            server_url = json.loads(raw2).get('server', '')
        except (ValueError, TypeError, AttributeError):
            continue
        link = urljoin(URL_MAIN, server_url)
        if link.startswith('//'):
            link = 'https:' + link
        if urlsplit(link).scheme in ('https', 'http'):
            out.append((link, qual))
    return out


def _unescape(text):
    """&amp;amp; -> & لحد ما يثبت (الموقع بيعمل escape أكتر من مرة)."""
    for _ in range(5):
        new = html_lib.unescape(text)
        if new == text:
            break
        text = new
    return text


@route(SITE, 'unchain')
def unchain(p):
    sUrl = p.require('sUrl')
    stream = _stream_unchain(sUrl)
    if not stream:
        kodi.log_error('arabseed unchain: no stream for %s' % sUrl)
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.start(stream, p)


def _find(pattern, text):
    m = re.search(pattern, text)
    return m.group(1) if m else ''
