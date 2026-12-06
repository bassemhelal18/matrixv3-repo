# -*- coding: utf-8 -*-
"""egydead.py - موقع EgyDead (النطاق الحالي egweg1.sbs، بيتغير: من الإعدادات).
Same interface as the other sites: menu / list / search / seasons / episodes /
hosts / pick. Written fresh for V3 from the live site (Nov 27, 2026).

How the site is laid out (live, WordPress):
  - card: <li class="movieItem"><a href title><img src> .. <span class="cat_name">
    The URL kind says what it is: /season/  /serie/  /episode/  /assembly/  else a movie.
    next page: <a class="next page-numbers" href=".../?page=2/">. search: /?s=TEXT (mixed).
  - episode layouts (all handled):
      1. /serie/<show>/ and the all-seasons page /serie/جميع-مواسم-.../ : block "seasons-list" = /season/ cards
      2. /season/<slug>/ : <div class="EpsList"><li><a href=/episode/..>حلقه N</a> (newest first) + its own seasons-list
      3. a season with no episodes yet: no EpsList -> a notice
      4. category/search cards are a MIX of /season/ /serie/ /episode/ (episodes are the majority):
         serie/season/episode cards are grouped into ONE row per show (same name; undated merges into the only dated one);
         the row opens the show's full season list (episode card: season from the episode page breadcrumb)
  - servers: GET shows none. POST View=1 to the same URL -> <ul class="serversList"><li data-link=URL>.
    Almost always one MegaMax server (/iframe/ID): megamax.py turns it into mirrors (streamhg, voe ...).
  - Cloudflare may challenge a plain client. Never bypassed: a refused request is logged and shown as a notice.
"""
import re
import sys
from html import unescape
from urllib.parse import quote, unquote, urljoin, urlsplit

import xbmc

from resources.lib import http, icons, items, kodi, hosters, megamax, meta, params, playback, resolve, resume, router, upnext, sitecfg

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'egydead'
DOMAIN = sitecfg.domain('egydead')
URL_MAIN = 'https://' + DOMAIN + '/'

# الأقسام من قايمة الموقع الحي (من غير الأنمي: مش مطلوب). (رقم الاسم، مسار)
SECTIONS = [
    (30010, 'category/english-movies/'),
    (30017, 'category/english-movies/english-movies-dubbed/'),
    (30011, 'category/افلام-عربي/'),
    (30013, 'category/افلام-اسيوية/'),
    (30014, 'category/افلام-تركية/'),
    (30018, 'category/hindi-movies/'),
    (30024, 'category/افلام-كرتون/'),
    (30196, 'category/افلام-وثائقية/'),
    (30202, 'category/عروض-وحفلات/'),
    (30195, 'assembly/'),
    (30020, 'series-category/english-series/'),
    (30200, 'series-category/english-series-dubbed/'),
    (30021, 'series-category/arabic-series/'),
    (30023, 'series-category/turkish-series/'),
    (30201, 'series-category/turkish-series-dubbed/'),
    (30163, 'series-category/asian-series/'),
    (30025, 'series-category/korean-series/'),
    (30028, 'series-category/indian-series/'),
    (30198, 'series-category/latino-series/'),
    (30199, 'series-category/african-series/'),
    (30197, 'series-category/documentary-series/'),
    (30203, 'series-category/cartoon-series/'),
    (30030, 'series-category/tv-shows/'),
]

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0.0.0 Safari/537.36')
BROWSER_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'ar,en-US;q=0.9,en;q=0.8',
    'Accept-Encoding': 'gzip',
}
JUNK_WORDS = ('مشاهدة', 'مشاهده', 'اون لاين', 'اونلاين', 'مترجمة', 'مترجم', 'مدبلجة', 'مدبلج', 'كامل', 'فيلم', 'مسلسل', 'برنامج')
# ترتيب الموسم بالكلمات (لو الرابط مفيهوش sNN)
ORDINALS = {'الاول': 1, 'الأول': 1, 'الثاني': 2, 'الثانى': 2, 'الثالث': 3, 'الرابع': 4, 'الخامس': 5, 'السادس': 6,
            'السابع': 7, 'الثامن': 8, 'التاسع': 9, 'العاشر': 10}
# هوستات V3 بيحلها لوحده (fallback) من غير ResolveURL: بتيجي أول
FIRST_DRIVERS = ('streamruby', 'uqload', 'vidmoly')
# محتاجين بصمة جهاز/Cloudflare: بيظهروا (ResolveURL ممكن يفتحهم عندك) بس آخر القايمة
LAST_DRIVERS = ('byse', 'doodstream')


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    """يحمّل صفحة. '' لو فشل (واللوج بيقول السبب)."""
    try:
        html = http.fetch(url, headers=dict(BROWSER_HEADERS), cookies=SITE, **kw)
    except http.FetchError as e:
        if e.reason in ('HTTP 403', 'HTTP 503'):
            kodi.log_error('egydead: Cloudflare challenge on this device (%s) for %s [%s]' % (e.reason, url, e.detail))
            kodi.notify_error(kodi.t(30166))
        else:
            kodi.log_error('egydead: request failed (%s)' % e)
        return ''
    if 'Just a moment' in html[:3000]:
        kodi.log_error('egydead: Cloudflare challenge page (HTTP 200) for %s' % url)
        kodi.notify_error(kodi.t(30166))
        return ''
    kodi.log('egydead: OK %d bytes %s' % (len(html), url))
    return html


def _digits(text, default=''):
    m = re.search(r'\d+', text.translate(str.maketrans('٠١٢٣٤٥٦٧٨٩', '0123456789')))
    return m.group(0) if m else default


def _kind(url):
    """نوع الرابط من المسار: season / serie / episode / assembly / movie."""
    first = urlsplit(url).path.strip('/').split('/')[0]
    return first if first in ('season', 'serie', 'episode', 'assembly') else 'movie'


def _clean_title(name):
    """يشيل كلام الموقع الزيادة ويطلع السنة. (مسلسل X الموسم 2 الحلقة 5 -> X)"""
    name = unescape(name)
    name = name.split('الموسم')[0].split('الحلقة')[0].split('الحلقه')[0]
    for w in JUNK_WORDS:
        name = name.replace(w, '')
    year = ''
    m = re.search(r'(?<!\d)((?:19|20)\d{2})\b', name)
    if m:
        year = m.group(1)
        name = name.replace(year, '')
    return re.sub(r'\s+', ' ', name).strip(' -:'), year


def _season_no(url, title=''):
    """رقم الموسم: من الرابط (-s05) أو من الكلمة (الخامس) أو من رقم بعد كلمة الموسم. الافتراضي 1."""
    m = re.search(r'-s(\d+)(?:e\d+)?/?$', unquote(urlsplit(url).path))
    if m:
        return str(int(m.group(1)))
    after = unescape(title).split('الموسم', 1)[1] if 'الموسم' in unescape(title) else ''
    d = _digits(after)
    if d:
        return str(int(d))
    for word, n in ORDINALS.items():
        if word in after.split('الحلقة')[0]:
            return str(n)
    return '1'


def _parse_cards(html):
    """كل كارت لوحده: (رابط، بوستر، عنوان كامل). مكرر الرابط بيتشال."""
    out, seen = [], set()
    for block in html.split('<li class="movieItem">')[1:]:
        href = re.search(r'<a\s[^>]*?href="([^"]+)"', block)
        title = re.search(r'<a\s[^>]*?title="([^"]*)"', block) or re.search(r'<h1 class="BottomTitle">([^<]*)<', block)
        if not href or not title:
            continue
        poster = re.search(r'<img[^>]+src="([^"]+)"', block)
        url = urljoin(URL_MAIN, unescape(href.group(1)))
        if url in seen:
            continue
        seen.add(url)
        out.append((url, poster.group(1) if poster else '', unescape(title.group(1))))
    return out


def _next_page(html):
    m = re.search(r'<a class="next page-numbers" href="([^"]+)"', html)
    return urljoin(URL_MAIN, unescape(m.group(1))) if m else ''


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + quote(path, safe='/-_.~')), icon=icons.for_string(sid))
            for sid, path in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


def _name_key(title):
    """مفتاح مقارنة اسم المسلسل: حروف وأرقام بس، من غير مسافات وعلامات، حروف صغيرة."""
    return re.sub(r'[\W_]+', '', unescape(title)).casefold()


def _group_shows(cards):
    """كروت المسلسلات (serie / season / episode) -> مسلسل واحد لكل اسم.
    القاعدة الآمنة: نفس الاسم بالظبط. اللي من غير سنة بيندمج في اللي بسنة لو في واحد بس بنفس الاسم؛
    لو في أكتر من سنة (مسلسلين بنفس الاسم) بنسيبهم منفصلين. الرابط الممثل: serie ثم season ثم episode."""
    groups = {}  # (اسم، سنة) -> {title, year, poster, url, kind}
    order = {'serie': 0, 'season': 1, 'episode': 2}
    for url, poster, full in cards:
        kind = _kind(url)
        title, year = _clean_title(full)
        if not title:
            continue
        g = groups.setdefault((_name_key(title), year), {'title': title, 'year': year, 'poster': poster, 'url': url, 'kind': kind, 'urls': set()})
        g['urls'].add(url)
        if order[kind] < order[g['kind']]:
            g.update(url=url, kind=kind, poster=poster or g['poster'])
    for key in [k for k in groups if not k[1]]:  # من غير سنة -> يندمج في الوحيد اللي بسنة
        dated = [k for k in groups if k[0] == key[0] and k[1]]
        if len(dated) == 1:
            und, d = groups.pop(key), groups[dated[0]]
            d['urls'] |= und['urls']
            if order[und['kind']] < order[d['kind']]:
                d.update(url=und['url'], kind=und['kind'], poster=und['poster'] or d['poster'])
    return list(groups.values())


def _rows(cards):
    """كروت -> صفوف. كل مسلسل صف واحد (بيفتح كل مواسمه). (rows، صفوف الـTMDb)"""
    rows, tmdb_rows, seen = [], [], set()
    series_cards = [c for c in cards if _kind(c[0]) in ('serie', 'season', 'episode')]
    shows = _group_shows(series_cards)
    done = set()
    for url, poster, full in cards:
        kind = _kind(url)
        title, year = _clean_title(full)
        if kind == 'assembly':
            rows.append(items.Item(unescape(full).replace('مشاهدة', '').strip() or title,
                                   _item_url('list', sUrl=url), poster=poster))
            continue
        if kind in ('serie', 'season', 'episode'):
            g = next((s for s in shows if url in s['urls']), None)
            if not g or id(g) in done:
                continue
            done.add(id(g))
            r = items.Item(g['title'], _item_url('show', sUrl=g['url'], sName=g['title'], sThumbnail=g['poster'], year=g['year'], mt='tvshow'),
                           poster=g['poster'], year=g['year'], mediatype='tvshow')
            rows.append(r)
            tmdb_rows.append(r)
            continue
        key = (title.casefold(), kind, year)
        if not title or key in seen:
            continue
        seen.add(key)
        action, folder = playback.row_target()
        r = items.Item(title, _item_url(action, sUrl=url, sName=title, sThumbnail=poster, year=year, mt='movie'),
                       poster=poster, year=year, mediatype='movie', is_folder=folder,
                       menu=[(kodi.t(30204), _item_url('collection', sUrl=url))])
        rows.append(r)
        tmdb_rows.append(r)
    return rows, tmdb_rows


def _strip_junk(text):
    for w in JUNK_WORDS:
        text = text.replace(w, '')
    return text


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
    rows, tmdb_rows = _rows(_parse_cards(html))
    if not rows:
        if html:
            kodi.notify('MatrixV3', kodi.t(30054))  # مفيش نتايج
        items.directory([])
        return
    meta.add_tmdb(tmdb_rows)
    nxt = _next_page(html)
    if nxt:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


# ---------- المواسم والحلقات ----------

def _season_block(html):
    """جزء seasons-list بس (من غير المسلسلات المقترحة تحته)."""
    start = html.find('class="seasons-list"')
    if start < 0:
        return ''
    end = html.find('related-posts', start)
    return html[start:end if end > 0 else len(html)]


def _parse_episodes(html):
    """[(رابط، رقم)] من EpsList، مرتبة بالرقم (الموقع بيعرضها من الأحدث)."""
    start = html.find('class="EpsList"')
    if start < 0:
        return []
    end = html.find('<div class="clr">', start)
    block = html[start:end if end > 0 else len(html)]
    found, nums = [], set()
    for url, label in re.findall(r'<li>\s*<a href="([^"]+)"[^>]*>(.*?)</a>', block, re.S):
        full = urljoin(URL_MAIN, unescape(url))
        num = _digits(re.sub(r'<[^>]+>', '', label)) or _digits(unquote(full).rsplit('e', 1)[-1])
        if not num:
            continue
        num = str(int(num))
        if num in nums:
            continue
        nums.add(num)
        found.append((full, num))
    found.sort(key=lambda f: int(f[1]))
    return found


def _season_entries(sUrl, html=None):
    """[{season, sUrl}] مرتبة بالرقم من seasons-list. لو مفيش: الصفحة نفسها موسم واحد."""
    html = _get(sUrl, referer=URL_MAIN) if html is None else html
    out, nums = [], set()
    for url, poster, full in _parse_cards(_season_block(html)):
        if _kind(url) != 'season':
            continue
        num = _season_no(url, full)
        if num in nums:
            continue
        nums.add(num)
        out.append({'season': num, 'sUrl': url, 'poster': poster})
    if not out:
        out.append({'season': _season_no(sUrl), 'sUrl': sUrl, 'poster': ''})
    out.sort(key=lambda e: int(e['season']))
    return out


@route(SITE, 'show')
def show(p):
    """مسلسل من قايمة: serie/season بيفتح مواسمه علطول. كارت حلقة: نفتح صفحتها ونلاقي موسمها من فتات الخبز، وبعدين المواسم."""
    sUrl = p.require('sUrl')
    if _kind(sUrl) == 'episode':
        page = _get(sUrl, referer=URL_MAIN)
        m = re.search(r'<li><a itemprop="url" href="(https?://[^"]+/season/[^"]+)"', page)
        if not m:
            kodi.log_error('egydead show: no season link on %s' % sUrl)
            kodi.notify('MatrixV3', kodi.t(30054))
            items.directory([])
            return
        p._d['sUrl'] = unescape(m.group(1))
    seasons(p)


@route(SITE, 'seasons')
def seasons(p):
    sUrl = p.require('sUrl')
    name = p.get('sName', '')
    poster = p.get('sThumbnail', '')
    html = _get(sUrl, referer=URL_MAIN)
    entries = _season_entries(sUrl, html)
    if len(entries) == 1 and entries[0]['sUrl'] == sUrl and _parse_episodes(html):  # مسلسل حلقاته على صفحته
        episodes(p)
        return
    rows = [items.Item('Season ' + e['season'],
                       _item_url('episodes', sUrl=e['sUrl'], sName=name, sThumbnail=poster, year=p.get('year', ''), season=e['season']),
                       poster=poster or e['poster'], season=e['season'], mediatype='season')
            for e in entries]
    kodi.log('egydead seasons: %d for %s' % (len(rows), name))
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _fetch_episodes(sUrl):
    return _parse_episodes(_get(sUrl, referer=URL_MAIN))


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
    season = p.get('season') or _season_no(sUrl)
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
    kodi.log('egydead episodes: %d for season %s of %s' % (len(rows), season, name))
    if not rows:  # موسم فاضي (لسه مفيش حلقات)
        kodi.log_error('egydead episodes: 0 found on %s' % sUrl)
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

def _server_links(page):
    """[(اسم، رابط)] من serversList بعد POST View=1."""
    block = page[page.find('serversList'):] if 'serversList' in page else ''
    block = block[:block.find('</ul>')] if '</ul>' in block else block
    out = []
    for link, name in re.findall(r'<li[^>]*data-link="([^"]+)"[^>]*>(.*?)</li>', block, re.S):
        out.append((re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', '', name))).strip() or 'Server', unescape(link).strip()))
    return out


def _expand(page_url, name, link):
    """سيرفر الموقع -> [(label, 'edmirror', 'رابط$$ريفرر')]. MegaMax بيتفتح لكل الـmirrors."""
    link = 'https:' + link if link.startswith('//') else link
    if not megamax.is_megamax(link):
        return hosters.keep([(name, 'edmirror', '%s$$%s' % (link, page_url))])
    found = megamax.mirrors(link, referer=page_url)
    host = urlsplit(link).netloc
    return _labeled(found, '', host, name)


def _rank(driver):
    d = driver.lower()
    return 0 if d in FIRST_DRIVERS else (2 if d in LAST_DRIVERS else 1)


def _labeled(found, prefix, host, name, skip=()):
    """mirrors -> سيرفرات. مرتبة: المحلولة عندنا أول، المحتاجة بصمة آخر (sort ثابت: الجودة زي ما هي).
    الهوستات المحجوبة (hosters.py: Cloudflare/ملفات مدفوعة) بتتشال، والمكرر (نفس الهوست + نفس الملف، مشاهدة أو تحميل) بيتشال."""
    out, seen = [], set(skip)
    for q, d, u in sorted(found, key=lambda m: _rank(m[1])):
        key = (d.lower(), _fid(u))  # نفس الهوست + نفس الملف مرة واحدة بس (مشاهدة أو تحميل)
        if megamax.is_locker(d, u) or key in seen:
            continue
        seen.add(key)
        out.append(('%s%s - %s' % (prefix, q or name, d), 'edmirror', '%s$$https://%s/' % (u, host)))
    return out


def _download_servers(page, page_url, skip=()):
    """روابط التحميل (ser-link) كسيرفرات كمان. MegaMax /download/ بيتفتح لكل الجودات."""
    out = []
    for link in re.findall(r'class="ser-link"[^>]*href="([^"]+)"', page):
        link = unescape(link)
        if megamax.is_megamax_download(link):
            found = megamax.downloads(link, referer=page_url)
            out += _labeled(found, '[DL] ', urlsplit(link).netloc, 'Download', skip=skip)
        elif not megamax.is_locker('', link):
            out.append(('[DL] ' + urlsplit(link).netloc, 'edmirror', '%s$$%s' % (link, page_url)))
    return out


def _fid(spec):
    path = urlsplit(spec.split('$$')[0]).path.rstrip('/').rsplit('/', 1)[-1]
    return re.sub(r'(?:embed-)?([\w-]+)(?:\.html)?$', r'\1', path)


def _collect(p):
    """كل السيرفرات: ([(label, 'edmirror', 'رابط$$ريفرر')], mv). None لو مفيش سيرفرات."""
    sUrl = p.require('sUrl')
    page = _get(sUrl, referer=URL_MAIN, post={'View': '1'})
    mv = meta.carry(p, page=sUrl)
    servers = []
    for name, link in _server_links(page):
        servers += _expand(sUrl, name, link)
    seen = {(l.split(' - ')[-1].lower(), _fid(s)) for l, k, s in servers}  # اللي اتعرض في المشاهدة
    servers += _download_servers(page, sUrl, seen)
    if not servers:
        kodi.log_error('egydead hosts: no servers on %s (page %d bytes)' % (sUrl, len(page)))
        return None, mv
    kodi.log('egydead hosts: %d servers for %s' % (len(servers), sUrl))
    return servers, mv


def _stream_mirror(spec):
    """mirror -> المحللات (V3 ثم ResolveURL ثم محلل V3 العام). مفيش حاجة غير الرابط العادي."""
    url, _, referer = spec.partition('$$')
    kodi.log('egydead: mirror -> %s' % urlsplit(url).netloc)
    stream = resolve.resolve_stream(url, quiet=True)
    if stream:
        return stream
    # بعض الهوستات مقفولة على صفحة الـembed: نعيد مرة بـReferer ($$ زي ResolveURL)
    kodi.log('egydead: retry %s with the embedding page as Referer' % urlsplit(url).netloc)
    return resolve.resolve_stream('%s$$%s' % (url, referer)) if referer else ''


playback.STREAMERS['edmirror'] = _stream_mirror


def _collection_link(html):
    """رابط سلسلة الأفلام (assembly) اللي الفيلم تابع ليها من صفحته (GET). '' لو مفيش."""
    for m in re.finditer(r'href="(https?://[^"]+/assembly/[^"/]+/)"', html or ''):
        return unescape(m.group(1))
    return ''


def _collection_of(movie_url):
    """صفحة الفيلم العادية فيها لينك السلسلة (صفحة الـPOST مفيهاش)."""
    return _collection_link(_get(movie_url, referer=URL_MAIN, cache_minutes=60))


@route(SITE, 'collection')
def collection(p):
    """من فيلم: افتح سلسلة الأفلام بتاعته (قايمة الأفلام)."""
    link = _collection_of(p.require('sUrl'))
    if not link:
        kodi.notify('MatrixV3', kodi.t(30205))  # الفيلم مش ضمن سلسلة
        return
    xbmc.executebuiltin('Container.Update(%s)' % _item_url('list', sUrl=link))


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
    coll = _collection_of(p.require('sUrl'))
    if coll:  # أول صف: باقي السلسلة
        rows.insert(0, items.Item(kodi.t(30204), _item_url('list', sUrl=coll), icon=icons.media('egydead')))
    items.directory(rows, content='videos')


@route(SITE, 'server')
def server(p):
    """سيرفر من القايمة: نحله ونشغّله."""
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
        kodi.log_error('egydead pick: no servers')
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play(servers, dict(mv, site=SITE), p.get('mode') or playback.mode())
