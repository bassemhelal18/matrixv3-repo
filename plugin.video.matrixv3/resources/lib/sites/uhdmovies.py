# -*- coding: utf-8 -*-
"""uhdmovies.py - موقع UHDMovies (النطاق الافتراضي: uhdmovies.ceo). أفلام ومسلسلات أجنبي، جودات 1080p-2160p.
Ported from MatrixV2 (sites/uhdmovies.py), same flow, same slower way (links are prepared when the title opens).
  - listing: <div class="entry-image"><a href title="Download NAME (YEAR)"> .. src=POSTER ; next: <a class="next page-numbers">
  - movie: buttons a.maxbutton-download-g-drive (one per quality); series: season markers <strong>Season N</strong>,
    episode buttons a.maxbutton-gdrive-episode (span.mb-text = "Episode N").
  - every button goes through the site's own link chain (uhdgate.py: waits its timers, no solver) -> direct .mkv.
"""
import hashlib
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from urllib.parse import quote, unquote, urljoin

from resources.lib import http, icons, items, kodi, meta, params, playback, resume, router, upnext, sitecfg, uhdgate

route = router.route
BASE = sys.argv[0] if sys.argv else 'plugin://plugin.video.matrixv3/'

SITE = 'uhdmovies'
DOMAIN = sitecfg.domain('uhdmovies')
URL_MAIN = 'https://' + DOMAIN + '/'
# القايمة: الأحدث، أفلام، مسلسلات (زي V2)
# (اسم، مسار، قسم مسلسلات؟) - كل صفحات web-series / tv-series / tv-shows مسلسلات، والباقي بيتحدد من العنوان
SECTIONS = [(30019, '', False), (30157, 'movies/', False), (30162, 'web-series/', True), (30224, 'tv-series/', True), (30225, 'tv-shows/', True)]
SEASON_END = '<p style="text-align: center;"><div class="mks_separator" style="border-bottom: 5px solid;">'


def _item_url(action, **kw):
    return params.build_url(BASE, site=SITE, action=action, **kw)


def _get(url, **kw):
    try:
        return http.fetch(url, cookies=SITE, **kw)
    except http.FetchError as e:
        kodi.log_error('uhdmovies: request failed (%s)' % e)
        return ''


def _is_series(url, title=''):
    """V2 كان بيبص على الرابط بس وبيفوّت مسلسلات كتير؛ هنا الرابط + العنوان (Season / S01E02 / Episode)."""
    u = unquote(url).lower()
    if any(w in u for w in ('season', 'episode', 'series', '-s0')):
        return True
    return bool(re.search(r'season|episode|\bS\d{1,2}E\d{1,3}\b|\bS\d{2}\b', unescape(title), re.I))


def _parse_cards(html):
    """[(رابط، اسم، سنة، بوستر، العنوان الكامل)] بنفس regex بتاعة V2. التكرار بالرابط (مش بالاسم، عشان أفلام بنفس الاسم وسنين مختلفة)."""
    out, seen = [], set()
    for url, name, year, poster in re.findall(r'<div class="entry-image">.*?<a href="(.*?)" title="Download (.*?) \((.*?)\).*?".*?src="(.*?)"', html, re.S):
        url = unescape(url)
        if url in seen:
            continue
        seen.add(url)
        full = re.search(r'<a href="%s" title="Download (.*?)"' % re.escape(url), html)
        out.append((url, unescape(name).strip(), year.split('-')[0] if '-' in year else year, poster, unescape(full.group(1)) if full else name))
    return out


def _next_url(html, cur):
    """رابط الصفحة التالية. الموقع بيحط على الرئيسية رابط فيه utm طويل، فبنبنيه نضيف: القسم + page/N/."""
    m = re.search(r'<a class="next page-numbers".*?href="(.*?)"', html, re.S)
    if not m:
        return ''
    nxt = unescape(m.group(1))
    n = re.search(r'/page/(\d+)/?(?:\?.*)?$', nxt)
    if not n:
        return nxt
    base = re.sub(r'/page/\d+/?(?:\?.*)?$', '/', cur.split('?')[0]).rstrip('/') + '/'
    return '%spage/%s/' % (base, n.group(1))


@route(SITE, 'menu')
def menu(p):
    rows = [items.Item(kodi.t(sid), _item_url('list', sUrl=URL_MAIN + path, kind='series' if ser else ''), icon=icons.for_string(30162 if ser else sid))
            for sid, path, ser in SECTIONS]
    rows.append(items.Item(kodi.t(30002), _item_url('search'), icon=icons.for_string(30002)))
    items.directory(rows, content='videos')


@route(SITE, 'search')
def search(p):
    text = kodi.keyboard(kodi.t(30002))
    if not text:
        return
    p._d['sUrl'] = URL_MAIN + 'search/' + quote(text, safe='')
    p._d['q'] = text
    listing(p)


@route(SITE, 'list')
def listing(p):
    html = _get(p.require('sUrl'), cache_minutes=60)
    wanted = p.get('q', '').casefold()
    rows = []
    force = p.get('kind') == 'series'
    for url, name, year, poster, full in _parse_cards(html):
        if wanted and wanted not in name.casefold():
            continue
        if force or _is_series(url, full):
            rows.append(items.Item(name, _item_url('seasons', sUrl=url, sName=name, sThumbnail=poster, year=year, mt='tvshow'),
                                   poster=poster, year=year, mediatype='tvshow'))
        else:
            action, folder = playback.row_target()
            rows.append(items.Item(name, _item_url(action, sUrl=url, sName=name, sThumbnail=poster, year=year, mt='movie'),
                                   poster=poster, year=year, mediatype='movie', is_folder=folder))
    if not rows:
        if html:
            kodi.notify('MatrixV3', kodi.t(30054))
        items.directory([])
        return
    meta.add_tmdb(rows)
    nxt = _next_url(html, p.require('sUrl'))
    if nxt and not wanted:
        rows.append(items.Item(kodi.t(30055), _item_url('list', sUrl=nxt, kind='series' if force else ''), icon=icons.media('next')))
    items.directory(rows, content='tvshows' if any(r.mediatype == 'tvshow' for r in rows) else 'movies')


# ---------- المواسم والحلقات ----------

def _season_markers(html):
    """[(نص العلامة، رقم الموسم)] من <strong>Season N</strong> (زي V2)."""
    out, seen = [], set()
    for whole, label in re.findall(r'((?:<strong>|<b>)((?:Season|SEASON|season).*?)(?:</strong>|</b>))', html):
        num = re.search(r'\d+', label)
        n = num.group(0) if num else '1'
        if n not in seen:
            seen.add(n)
            out.append((whole, n))
    return out


def _title_first_season(html):
    """أول رقم موسم في عنوان الصفحة (Season 2-3 -> 2). مفيش = 1."""
    m = re.search(r'<h1 class="entry-title">(.*?)</h1>', html, re.S)
    n = re.search(r'Season\s*0*(\d+)', unescape(m.group(1)) if m else '', re.I)
    return n.group(1) if n else '1'


def _season_rows(html):
    """[(علامة، رقم)] للمواسم. لو في حلقات قبل أول علامة (الموسم الأول بيتكتب في العنوان بس) بنضيفها كموسم بعلامة '^'."""
    marks = _season_markers(html)
    if not marks:
        return [('', '1')]
    first = html.find(marks[0][0])
    if first > 0 and _episode_buttons(html[:first]):
        lead = _title_first_season(html)
        if lead not in [n for _w, n in marks]:
            marks.insert(0, ('^' + marks[0][0], lead))
    return marks


@route(SITE, 'seasons')
def seasons(p):
    html = _get(p.require('sUrl'))
    name, poster = p.get('sName', ''), p.get('sThumbnail', '')
    marks = _season_rows(html)
    rows = [items.Item('Season ' + n, _item_url('episodes', sUrl=p.get('sUrl'), sName=name, sThumbnail=poster, year=p.get('year', ''), season=n, mark=whole),
                       poster=poster, season=n, mediatype='season') for whole, n in marks]
    meta.safe_decorate(rows, name, p.get('year', ''))
    items.directory(rows, content='seasons')


def _episode_buttons(html):
    """{رقم الحلقة: [روابط الزرار]} من a.maxbutton-gdrive-episode (ترتيب الظهور)."""
    out = {}
    for tag, text in re.findall(r'(<a\b[^>]*maxbutton-gdrive-episode[^>]*>)(.*?)</a>', html, re.S):
        href = re.search(r'href="([^"]+)"', tag)
        num = re.search(r'\d+', re.sub(r'<[^>]+>', '', text))
        if href and num:
            out.setdefault(num.group(0), []).append(unescape(href.group(1)))
    return out


def _short_label(text):
    """'Series S02 2160p AMZN DV HDR [Hindi..] (grp) [ 7.33 GB/ E ]' -> '2160p | 7.33GB/E | AMZN DV HDR (grp)'."""
    text = re.sub(r'\s+', ' ', text or '').strip()
    res = re.search(r'(\d{3,4}p|4[kK])\b', text)
    size = re.search(r'\[\s*([\d.,]+\s*[KMG]B)\s*(?:/\s*(E))?\s*\]', text)
    rest = text[res.end():] if res else text
    rest = re.sub(r'\[[^\]]*\]?', '', rest).replace('|', '/').replace('~', '-')
    rest = re.sub(r'\s+', ' ', re.sub(r'(?<!\d)\.|\.(?!\d)', ' ', rest)).strip(' -()')
    parts = [res.group(1) if res else '', (size.group(1).replace(' ', '') + ('/E' if size.group(2) else '')) if size else '', rest[:50]]
    return ' | '.join(x for x in parts if x) or text[:80]


def _episode_labeled(html):
    """{رقم الحلقة: [(label, href)]}: الـlabel هو سطر الجودة اللي فوق مجموعة الأزرار (مثلاً '2160p 4k HDR [10 GB/E]')."""
    out, label, last = {}, '', 0
    for m in re.finditer(r'<a\b[^>]*maxbutton-gdrive-(?:episode|zip)[^>]*>(.*?)</a>', html, re.S):
        tag = re.match(r'<a\b[^>]*>', m.group(0)).group(0)
        gap = re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', html[last:m.start()]))).strip()
        last = m.end()
        gap = re.split(r'(?:Season|SEASON|season)\s*\d+|Zip\s*/\s*Pack|Episode\s*\d+', gap)[-1].strip(' -|:')
        if gap and re.search(r'\d{3,4}p|4[kK]|GB', gap):
            label = _short_label(gap)
        href = re.search(r'href="([^"]+)"', tag)
        num = re.search(r'\d+', re.sub(r'<[^>]+>', '', m.group(1)))
        if 'gdrive-episode' in tag and href and num:
            out.setdefault(num.group(0), []).append((label, unescape(href.group(1))))
    return out


def _season_slice(html, mark):
    """جزء الموسم من الصفحة (زي V2): من العلامة لحد الفاصل، أو لحد gridlove-author."""
    if mark.startswith('^'):  # الجزء اللي قبل أول علامة موسم
        return html[:html.find(mark[1:])] if mark[1:] in html else html
    if not mark or mark not in html:
        return html
    part = html[html.find(mark):]
    end = part.find(SEASON_END, len(mark))
    if end > 0:
        part = part[:end]
    if 'Choose Episode Number to Download' not in part:
        full = html[html.find(mark):]
        alt = full.find('<div class="gridlove-author">')
        part = full[:alt] if alt > 0 else full
    return part


@route(SITE, 'episodes')
def episodes(p):
    html = _get(p.require('sUrl'))
    name, poster, season = p.get('sName', ''), p.get('sThumbnail', ''), p.get('season', '1')
    lab = _episode_labeled(_season_slice(html, p.get('mark', '')))
    found = {n: [h for _l, h in v] for n, v in lab.items()}
    action, folder = playback.row_target()
    nums = sorted(found, key=int)
    upnext.remember(SITE, name, season, [(n, p.require('sUrl')) for n in nums])
    rows = [items.Item('Episode ' + n, _item_url(action, sUrl=p.require('sUrl'), links=' '.join(found[n]), labels='~'.join(l for l, _h in lab[n]), sName=name, sThumbnail=poster,
                                                 year=p.get('year', ''), mt='episode', season=season, episode=n),
                       poster=poster, season=season, episode=n, mediatype='episode', is_folder=folder) for n in nums]
    if not rows:
        kodi.log_error('uhdmovies episodes: 0 found on %s' % p.get('sUrl'))
        kodi.notify('MatrixV3', kodi.t(30054))
    meta.safe_decorate(rows, name, p.get('year', ''), season)
    for r in rows:
        if resume.is_watched(SITE, name, season, r.episode):
            r.extra['playcount'] = 1
        else:
            r.resume = resume.progress(SITE, name, season, r.episode)
    items.directory(rows, content='episodes')


# ---------- السيرفرات والتشغيل ----------

def _movie_buttons(html):
    return [unescape(h) for h in re.findall(r'<a(?=[^>]*class="[^"]*maxbutton-download-g-drive)(?=[^>]*href="([^"]+)")[^>]*>', html)]


def _movie_labeled(html):
    """[(label, href)] لكل زرار جودة: 'الدقة | الحجم | باقي المواصفات' من السطر اللي فوق الزرار."""
    out = []
    for m in re.finditer(r'<a(?=[^>]*class="[^"]*maxbutton-download-g-drive)(?=[^>]*href="([^"]+)")[^>]*>', html):
        text = re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', html[max(0, m.start() - 900):m.start()])))
        found = re.findall(r'(\d{3,4}p|4K)\b(.*?)\[\s*([\d.,]+\s*[KMG]B)\s*\]', text)
        label = ''
        if found:
            res, mid, size = found[-1]
            mid = re.sub(r'\[[^\]]*\]', '', mid)  # شيل [Hindi DDP ...]
            mid = re.sub(r'\s+', ' ', mid).strip()
            label = ('%s | %s | %s' % (res, size.replace(' ', ''), mid)).strip(' |')
        out.append((label, unescape(m.group(1))))
    return out


# ---------- تسريع: الأزرار بالتوازي + كاش قصير لكل زرار ----------
# عدّادات الموقع نفسها بتتنفّذ زي ما هي (مفيش تخطي). بس كل زرار في thread لوحده،
# فالوقت = أبطأ زرار مش مجموع الكل. The site's own timers are still waited out.
LINK_CACHE_SECONDS = 600
MAX_PARALLEL = 8


def _cache_path(link):
    d = os.path.join(kodi.profile_path(), 'cache')
    if not os.path.isdir(d):
        os.makedirs(d)
    return os.path.join(d, 'uhd_' + hashlib.sha1(link.encode('utf-8')).hexdigest() + '.json')


def _cache_clear():
    d = os.path.join(kodi.profile_path(), 'cache')
    if os.path.isdir(d):
        for n in os.listdir(d):
            if n.startswith('uhd_'):
                try:
                    os.remove(os.path.join(d, n))
                except OSError:
                    pass


def _cache_get(link):
    try:
        path = _cache_path(link)
        if time.time() - os.path.getmtime(path) < LINK_CACHE_SECONDS:
            with open(path, encoding='utf-8') as f:
                got = json.load(f)
            return [(a, b) for a, b in got] or None
    except (OSError, ValueError, TypeError):
        pass
    return None


def _cache_put(link, got):
    if not got:
        return  # الفاشل مبيتخزنش
    try:
        path = _cache_path(link)
        tmp = path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(got, f)
        os.replace(tmp, path)
    except OSError:
        pass


def _resolve_one(link):
    got = _cache_get(link)
    if got:
        kodi.log('uhdmovies: button result from cache')
        return got
    try:
        got = uhdgate.resolve(link)
    except Exception as e:  # thread واحد مينزلش الباقي
        kodi.log_error('uhdmovies: button failed (%s)' % e.__class__.__name__)
        got = []
    _cache_put(link, got)
    return got


def _resolve_all(links):
    """نتيجة كل زرار بنفس ترتيب الأزرار."""
    if len(links) <= 1:
        return [_resolve_one(u) for u in links]
    started = time.time()
    with ThreadPoolExecutor(max_workers=min(len(links), MAX_PARALLEL)) as ex:
        out = list(ex.map(_resolve_one, links))
    kodi.log('uhdmovies: %d buttons resolved in parallel in %.1f s' % (len(links), time.time() - started))
    return out


def _collect(p):
    """كل روابط mkv: ([(label, 'uhdlink', رابط)], mv). كل زرار بيعدي على سلسلة الموقع (بطيئة، زي V2).
    كل زرار = صف (أو اتنين: zfile و wfile). الاسم فيه الجودة والحجم. مفيش دمج غير لو نفس الرابط بالظبط."""
    sUrl = p.require('sUrl')
    if p.get('links'):
        urls = p.get('links', '').split()
        labs = p.get('labels', '').split('~') if p.get('labels') else []
        pairs = [(labs[i] if len(labs) == len(urls) else '', u) for i, u in enumerate(urls)]
    else:
        pairs = _movie_labeled(_get(sUrl))
    mv = meta.carry(p, page=sUrl)
    servers, seen = [], set()
    results = _resolve_all([link for _l, link in pairs])  # كل الأزرار مع بعض (العدّادات بتجري بالتوازي)
    for i, ((label, link), got) in enumerate(zip(pairs, results), 1):
        kodi.log('uhdmovies button %d/%d [%s]: %d links' % (i, len(pairs), label[:50], len(got)))
        for k, (name, url) in enumerate(got):
            if url in seen:
                kodi.log('uhdmovies button %d: duplicate link skipped' % i)
                continue
            seen.add(url)
            row = label or name
            if label and len(got) > 1:
                row = '%s (%s)' % (row, 'AB'[k] if k < 2 else k + 1)  # نسختين لنفس الجودة
            servers.append((row[:100], 'uhdlink', url))
    if not servers:
        kodi.log_error('uhdmovies hosts: no links from %d buttons on %s' % (len(pairs), sUrl))
        return None, mv
    kodi.log('uhdmovies hosts: %d links from %d buttons for %s' % (len(servers), len(pairs), sUrl))
    return servers, mv


playback.STREAMERS['uhdlink'] = lambda spec: spec  # رابط mkv مباشر جاهز (مع هيدرز Kodi)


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
    playback.start(p.require('spec'), p)


@route(SITE, 'pick')
def pick(p):
    servers, mv = _collect(p)
    if not servers:
        kodi.notify_error(kodi.t(30053))
        items.fail_resolved()
        return
    playback.pick_and_play(servers, dict(mv, site=SITE), p.get('mode') or playback.mode())
