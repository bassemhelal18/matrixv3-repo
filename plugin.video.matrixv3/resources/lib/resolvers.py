# -*- coding: utf-8 -*-
"""resolvers.py - حزمة محللات V3: بتشتغل قبل ResolveURL.
V3's resolver pack. ResolveURL does not know the Arabic-scene hosters
(govid, uppom/sama-share, stardima, vidtube), so these small resolvers run
BEFORE ResolveURL. Each matches by domain, fetches the page, extracts a
playable link. Returning None hands the URL to ResolveURL as usual.
VidTube was rebuilt fresh against the live /d/ download flow (embeds are
disabled sitewide). moshahda + hibridvod dropped: both dead Nov 26, 2026.
Every resolver is offline-testable: pass a fetch(url, referer) stub.
"""
import json
import re
from html import unescape
from urllib.parse import quote

from resources.lib import http
from resources.lib import kodi

UA = http.UA


def _default_fetch(url, referer=''):
    try:
        return http.fetch(url, referer=referer)
    except http.FetchError:
        return ''


def _best_labeled_mp4(html, fetch):
    """jwplayer style: file:"url",label:"720p" -> highest quality url."""
    matches = re.findall(r'file:\s*"([^"]+)",\s*label:\s*"([^"]+)"', html)
    if not matches:
        return ''
    def score(m):
        n = re.search(r'(\d+)', m[1])
        return int(n.group(1)) if n else 0
    return sorted(matches, key=score)[-1][0]


class GovIdResolver(object):
    """govid.me / govad.me - jwplayer labeled sources."""
    domains = ('govid.me', 'govad.me', 'govid.co', 'gov1d.')

    def resolve(self, url, fetch):
        m = re.search(r'(?:embed-|/v/|/e/)([\w-]+)', url)
        if not m:
            return ''
        page = fetch('https://govid.me/embed-%s.html' % m.group(1))
        return _best_labeled_mp4(page, fetch)


class UppomResolver(object):
    """uppom.live / sama-share.com - jwplayer labeled sources."""
    domains = ('uppom', 'sama-share')

    def resolve(self, url, fetch):
        page = fetch(url)
        return _best_labeled_mp4(page, fetch)


class StardimaResolver(object):
    """stardima - m3u8/mp4 in player config."""
    domains = ('stardima',)

    def resolve(self, url, fetch):
        page = fetch(url)
        m = re.search(r'sources:\s*\[\s*\{\s*file:\s*"([^"]+)"', page) or \
            re.search(r'file:\s*"([^"]+\.(?:m3u8|mp4)[^"]*)"', page)
        return m.group(1) if m else ''


VIDTUBE_ORIGIN = 'https://down.vidtube.one/'


_MEDIA_LINK = re.compile(
    r'''(?:href|src|file)\s*[=:]\s*["'](https?://[^"'\s<>]+?\.(mp4|m3u8)(?:\?[^"'\s<>]*)?)["']''', re.I)


def media_links(page):
    """(mp4، m3u8) من صفحة VidTube بالترتيب اللي ظهر فيه. مابيشغّلش حاجة، بس بيقرا الصفحة."""
    mp4, hls = [], []
    for link, ext in _MEDIA_LINK.findall(unescape(page or '')):
        (mp4 if ext.lower() == 'mp4' else hls).append(link)
    return mp4, hls


def is_vidtube(stream_url):
    """الرابط جاي من VidTube؟ (الـOrigin في هيدرز التشغيل بتاعه فيه vidtube)."""
    header = stream_url.partition('|')[2]
    origins = [h.split('=', 1)[1] for h in header.split('&') if h.startswith('Origin=')]
    return any('vidtube' in o.lower() for o in origins)


class VidTubeResolver(object):
    """vidtube.one / down.vidtube.one.
    Embeds are disabled sitewide ("Embeds disabled2"), so the old embed
    scrape is dead. The /d/<id>.html download page lists quality variants
    (l < n < h < x); each variant page holds a direct CDN link.
    Order: the best-quality mp4 (variants tried from _x down); if no variant
    has an mp4, the first HLS link found (played direct, without the stream engine).
    """
    domains = ('vidtube',)
    QUALITY_ORDER = ('_l', '_n', '_h', '_x')  # ascending; _x = 1080p

    def resolve(self, url, fetch):
        m = re.search(r'vidtube\.one/(?:embed-|d/)([\w-]+?)(?:\.html)?$', url)
        if not m:
            return ''
        vid = m.group(1)
        host = 'down.vidtube.one' if 'down.' in url else 'vidtube.one'
        listing = fetch('https://%s/d/%s.html' % (host, vid))
        # روابط الجودات في صفحة التحميل: /d/<id>_x إلخ
        variants = re.findall(r'href="(/d/%s(_[lnhx])\.html)"' % re.escape(vid), listing)
        if variants:
            best_first = sorted(set(variants), key=lambda v: self.QUALITY_ORDER.index(v[1]), reverse=True)
            pages = (fetch('https://%s%s' % (host, path)) for path, _ in best_first)  # صفحة صفحة: أول mp4 بيوقف
        else:
            pages = iter([listing])  # الصفحة نفسها فيها الرابط (جودة واحدة)
        first_hls = ''
        for page in pages:
            mp4, hls = media_links(page)
            if mp4:
                return mp4[0]  # أعلى جودة فيها mp4 (الـmp4 بيتشغّل عادي من غير inputstream)
            if hls and not first_hls:
                first_hls = hls[0]
        return first_hls


class FileMirageResolver(object):
    """filemirage.com/file/<id>: زرار Download بيعمل JS redirect لـ /file/direct/<uuid> (من غير كابتشا ولا Cloudflare)،
    وده بيحوّل 302 لـ store*.filemirage.com/f/<uuid> (video/mp4 بيدعم Range). بنتبع التحويل من غير تنزيل الملف."""
    domains = ('filemirage',)

    def resolve(self, url, fetch):
        if not re.search(r'filemirage\.com/file/[\w-]+/?$', url):
            return ''
        page = fetch(url)
        m = re.search(r'location\.href\s*=\s*"(https://filemirage\.com/file/direct/[\w-]+)"', page or '')
        if not m:
            kodi.log('filemirage: no direct button in page (len=%d)' % len(page or ''))
            return ''
        final = http.final_url(m.group(1), referer=url)
        return final if final.startswith('https://') and final != m.group(1) and 'filemirage.com' in final else ''


class FrStreamResolver(object):
    """frstream.life (FireStream). صفحة /e/ بتاعة المشغل مشفرة (JS)، لكن /d/<id> صفحة عادية فيها JSON
    فيه downloadUrl (mp4 موقّع من غير كابتشا). بنحوّل /e/ لـ/d/ ونقرا الرابط. لو الـCDN رجّع 500 هنشوفه في اللوج."""
    domains = ('frstream',)

    def resolve(self, url, fetch):
        m = re.search(r'frstream\.life/(?:e|d|v)/([\w-]+)', url)
        if not m:
            return ''
        page = fetch('https://frstream.life/d/%s' % m.group(1)) or ''
        d = re.search(r'"downloadUrl"\s*:\s*"(https:[^"]+)"', page)
        if not d:
            kodi.log('frstream: no downloadUrl in /d/ page (len=%d)' % len(page))
            return ''
        try:
            link = json.loads('"%s"' % d.group(1))
        except ValueError:
            return ''
        return link if re.match(r'https://[\w.-]+/', link) else ''


RESOLVERS = [GovIdResolver(), UppomResolver(), StardimaResolver(), VidTubeResolver(), FileMirageResolver(), FrStreamResolver()]

HOST_DOMAINS = {'vidtube': 'vidtube.one', 'govid': 'govid.me',
                'uppom': 'uppom.live', 'sama-share': 'sama-share.com',
                'stardima': 'stardima.com'}


def _match(url):
    low = url.lower()
    for r in RESOLVERS:
        for d in r.domains:
            if d in low:
                return r
    return None


def resolve_host(host, media_id, fetch=None):
    """مدخل host+mediaID: يبني رابط embed ويكمل عادي. None = ResolveURL."""
    domain = HOST_DOMAINS.get((host or '').lower())
    if not domain:
        return None
    return resolve('https://%s/embed-%s' % (domain, media_id), fetch=fetch)


def resolve(url, fetch=None):
    """يرجع لينك شغال لهوستر معروف، أو None عشان ResolveURL يكمل.
    علامة $$referer القديمة بتتفصل هنا وتتستخدم في الطلب وفي هيدرز التشغيل.
    Never raises."""
    try:
        referer = ''
        if '$$' in url:
            url, referer = url.split('$$', 1)
        resolver = _match(url)
        if not resolver:
            return None
        fetch = fetch or _default_fetch
        link = resolver.resolve(url, fetch)
        if link and link.startswith('http'):
            kodi.log('pack resolver %s handled %s' % (type(resolver).__name__, url.split('/')[2]))
            vidtube = isinstance(resolver, VidTubeResolver)
            if vidtube:  # الفيديو بيتفتح من صفحة التحميل نفسها (زي المتصفح): Referer وOrigin بتوعها
                referer = VIDTUBE_ORIGIN
            headers = '|User-Agent=' + UA + '&verifypeer=false'
            if referer:
                headers += '&Referer=' + quote(referer, safe='')
            if vidtube:
                headers += '&Origin=' + quote(VIDTUBE_ORIGIN, safe='')
            return link + headers
        return None
    except Exception as e:
        kodi.log_error('pack resolver failed: %s' % e)
        return None
