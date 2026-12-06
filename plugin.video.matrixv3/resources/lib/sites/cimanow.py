# -*- coding: utf-8 -*-
"""cimanow.py - PARKED / متوقف دلوقتي: not registered, not in menus (Turnstile gateway).
cimanow.py - موقع CimaNow (النطاق الحالي: cimanow.cc).
Same clean interface as arabseed: menu / list / search / seasons / episodes / hosts.
Notes on the site's quirks (verified live Nov 26, 2026):
- Pages may be obfuscated by "cimanow_HTML_encoder" -> _decode_page() appends
  the hidden characters back.
- The watch page is <movie url> + 'watching/'.
- Servers live behind <li data-index data-id>; each one is an AJAX call to
  core.php?action=switch which answers with an <iframe src>.
- cimanowtv links need the site as Referer -> carried as $$<url>.
"""
import base64
import re
import sys
from urllib.parse import quote, unquote, urlsplit

from resources.lib import http, icons, items, kodi, params, meta, router

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'cimanow'
DOMAIN = kodi.setting('plugin_cimanow.domain', 'cimanow.cc')
URL_MAIN = 'https://' + DOMAIN + '/'

# الأقسام - اتجرّبت على الموقع الحي ٢٦ نوفمبر ٢٠٢٦ (18 عنصر في كل قسم)
SECTIONS = [
    (30010, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a%d8%a9/'),  # أفلام أجنبية
    (30011, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%b9%d8%b1%d8%a8%d9%8a%d8%a9/'),        # أفلام عربية
    (30016, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%a7%d9%86%d9%8a%d9%85%d9%8a%d8%b4%d9%86/'),  # أنيميشن
    (30018, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d9%87%d9%86%d8%af%d9%8a%d8%a9/'),        # هندية
    (30033, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d9%83%d9%88%d8%b1%d9%8a%d8%a9/'),        # كورية
    (30014, 'category/%d8%a7%d9%81%d9%84%d8%a7%d9%85-%d8%aa%d8%b1%d9%83%d9%8a%d8%a9/'),        # تركية
    (30020, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a7%d8%ac%d9%86%d8%a8%d9%8a%d8%a9/'),  # مسلسلات أجنبية
    (30021, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%b9%d8%b1%d8%a8%d9%8a%d8%a9/'),        # مسلسلات عربية
    (30024, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%a7%d9%86%d9%8a%d9%85%d9%8a%d8%b4%d9%86/'),  # كرتون/أنيميشن
    (30023, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d8%aa%d8%b1%d9%83%d9%8a%d8%a9/'),        # تركية
    (30025, 'category/%d9%85%d8%b3%d9%84%d8%b3%d9%84%d8%a7%d8%aa-%d9%83%d9%88%d8%b1%d9%8a%d8%a9/'),        # كورية
    (30032, 'category/%d8%b1%d9%85%d8%b6%d8%a7%d9%86-2026/'),                                   # رمضان
]
URL_SEARCH = URL_MAIN + '?s=%s'
SWITCH_URL = URL_MAIN + '/wp-content/themes/Cima%20Now%20New/core.php'


def _decode_page(page):
    """فك تشويش cimanow_HTML_encoder: حروف مخبأة في سكريبت base64."""
    if 'cimanow_HTML_encoder' not in page:
        return page
    t_script = re.findall(r'<script.*?;.*?\'(.*?);', page, re.S)
    t_int = re.findall(r'/g.....(.*?)\)', page, re.S)
    if t_script and t_int:
        script = t_script[0].replace("'", '').replace('+', '').replace('\n', '')
        for elm in script.split('.'):
            try:
                c_elm = base64.b64decode(elm + '==').decode()
            except Exception:
                continue
            nums = re.findall(r'\d+', c_elm)
            if nums:
                page += chr(int(nums[0]) + int(t_int[0]))
    return page


def _fetch(url, **kw):
    return _decode_page(http.fetch(url, **kw))


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path),
                       icon=icons.for_string(sid))
            for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows)


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['sUrl'] = URL_SEARCH % quote(text)
    p._d['search'] = text
    listing(p)


def _parse_cards(html):
    """كل كارت على حدة (الأسطر والمسافات بتتغير): [(url, year, name, poster)]."""
    out = []
    for card in html.split('<article aria-label="post">')[1:]:
        card = card.split('</article>')[0]
        url = re.search(r'<a\s+href="([^"]+)"', card)
        name = re.search(r'aria-label="title">\s*([^<]+?)\s*<em>', card)
        year = re.search(r'aria-label="year">\s*([^<]*?)\s*</li>', card)
        poster = re.search(r'data-src="([^"]+)"', card)
        if not (url and name):
            kodi.log_error('cimanow cards: card without url/title skipped')
            continue
        out.append((url.group(1), year.group(1) if year else '', name.group(1),
                    (poster.group(1) if poster else '').split('?')[0]))
    kodi.log('cimanow cards: %d parsed' % len(out))
    return out


@route(SITE, 'list')
def listing(p):
    sUrl = p.require('sUrl')
    wanted = p.get('search', '')
    html = _fetch(sUrl, referer=sUrl, cache_minutes=60)
    found = _parse_cards(html)
    if not found:
        if re.search(r'Just a moment|cf-challenge|turnstile|Attention Required', html, re.I):
            kodi.log_error('cimanow list: Cloudflare challenge page (%d bytes) on %s' % (len(html), sUrl))
            kodi.notify('MatrixV3', 'CimaNow: Cloudflare challenge / blocked')
        else:
            kodi.log_error('cimanow list: 0 cards (%d bytes) on %s' % (len(html), sUrl))
            kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    rows, seen = [], set()
    for url, year, name, poster in found:
        name = name.strip()
        if wanted and wanted.casefold() not in name.casefold():
            continue
        if name in seen:
            continue
        seen.add(name)
        series = 'مسلسل' in unquote(url)
        rows.append(items.Item(
            name, _item_url('seasons' if series else 'hosts',
                            sUrl=url, sName=name, sThumbnail=poster, year=year,
                            mt='tvshow' if series else 'movie'),
            poster=poster, year=year,
            mediatype='tvshow' if series else 'movie'))
    meta.add_tmdb(rows)
    if not wanted:
        cur = re.search(r'<li class="active"><a\s*href="(.*?)">(\d+)</a>', html)
        if cur:
            base = cur.group(1).split('page')[0]
            rows.append(items.Item(kodi.t(30055), _item_url(
                'list', sUrl='%s/page/%d' % (base, int(cur.group(2)) + 1)), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    name = p.get('sName', '')
    poster = p.get('sThumbnail', '')
    html = _fetch(sUrl, referer=sUrl)
    found = re.findall(r'<a\s*href="([^<]+)">([^<]+)<em>', html)
    rows = []
    for url, label in found:
        num = label.replace('الموسم', '').strip()
        if not num.isdigit():
            continue
        rows.append(items.Item(
            'Season ' + num,
            _item_url('episodes', sUrl=url.strip(), sName=name, sThumbnail=poster, year=p.get('year', ''), season=num),
            poster=poster, season=num, mediatype='season'))
    if not rows:
        rows.append(items.Item(
            'Season 1',
            _item_url('episodes', sUrl=sUrl.strip(), sName=name, sThumbnail=poster, year=p.get('year', ''), season='1'),
            poster=poster, season='1', mediatype='season'))
    meta.safe_decorate(rows, name, p.get('year', ''))
    kodi.log('cimanow seasons: %d' % len(rows))
    items.directory(rows, content='seasons')


@route(SITE, 'episodes')
def episodes(p):
    sUrl = p.require('sUrl')
    html = _fetch(sUrl, referer=sUrl)
    block = re.search(r'id="eps">(.*?)(?:<footer>|</ul>)', html, re.S)
    found = re.findall(r'href="([^"]+)".*?<em>(.*?)</em>', block.group(1) if block else '', re.S)
    rows = [items.Item(
        'Episode ' + num,
        _item_url('hosts', sUrl=url, sName=p.get('sName', ''), sThumbnail=p.get('sThumbnail', ''),
                  year=p.get('year', ''), mt='episode', season=p.get('season', '1'), episode=num),
        poster=p.get('sThumbnail', ''), season=p.get('season', '1'),
        episode=num, mediatype='episode')
        for url, num in found if num.strip()]
    rows.sort(key=lambda r: int(r.episode) if str(r.episode).strip().isdigit() else 0)  # الموقع بيعرضها من الأحدث
    kodi.log('cimanow episodes: %d' % len(rows))
    meta.safe_decorate(rows, p.get('sName', ''), p.get('year', ''), p.get('season', '1'))
    items.directory(rows, content='episodes')


def _server_ids(html):
    """[(data-index, data-id)] من كل <li>. ترتيب الخصائص بيتغير (data-id قبل data-index)."""
    out = []
    for tag in re.findall(r'<li\b[^>]*data-index="[^"]*"[^>]*>', html):
        index = re.search(r'data-index="([^"]*)"', tag).group(1)
        sid = re.search(r'data-id="([^"]*)"', tag)
        if sid and index != '00' and (index, sid.group(1)) not in out:
            out.append((index, sid.group(1)))
    return out


@route(SITE, 'hosts')
def hosts(p):
    """صفحة watching -> سيرفرات (data-index/data-id) -> core.php switch -> iframe."""
    sUrl = p.require('sUrl')
    name = p.get('sName', '')
    html = _fetch(sUrl + 'watching/', mobile=True,
                  referer='https://rm.freex2line.online/')
    rows = []
    seen = set()
    full = meta.item_fields(meta.for_play(p))  # ميتاداتا كاملة على صف السيرفر
    servers = _server_ids(html)
    kodi.log('cimanow hosts: %d server entries on %s (%d bytes)' % (len(servers), sUrl, len(html)))
    if not servers:
        # الموقع بيرجّع الصفحة الرئيسية لو الطلب مجاش من بوابة الروابط (Turnstile + توكن)
        kodi.log_error('cimanow hosts: no data-index/data-id servers (page looks like %s)' %
                       ('the home page: gateway/token required' if 'canonical" href="https://cimanow.cc/"' in html
                        else 'unknown'))
        kodi.notify('MatrixV3', 'CimaNow: server list blocked (gateway/Turnstile)')
    for index, sid in servers:
        answer = http.fetch(
            SWITCH_URL + '?action=switch&index=%s&id=%s' % (index, sid),
            mobile=True, referer=URL_MAIN, ajax=True,
            post={'action': 'switch', 'index': index, 'id': sid})
        for src in re.findall(r'<iframe.+?src="([^"]+)"', answer):
            if 'youtube' in src:
                continue
            if src.startswith('//'):
                src = 'https:' + src
            play_url = src + ('$$' + URL_MAIN if 'cimanowtv' in src else '')
            host = urlsplit(src).netloc or src
            label = 'CimaNow' if 'cimanowtv' in src else host
            if play_url in seen:
                continue
            seen.add(play_url)
            rows.append(items.Item(
                label, _item_url('play', url=play_url, **meta.carry(p)),
                is_folder=False, **full))
    items.directory(rows)
