# -*- coding: utf-8 -*-
"""megamax.py - صفحة MegaMax (Inertia.js): تجيب كل الـ mirrors (streamhg, voe, mixdrop ...).
MegaMax iframe pages are Inertia apps. Step 1: GET the iframe page, read the page
version from its data-page JSON. Step 2: GET the same URL as a partial Inertia
request: props.streams.data[] = quality rows, each with mirrors [{driver, link}].
No key, no cookie, no solver: plain requests only. Reusable by any site that embeds MegaMax.
"""
import json
import re
from html import unescape
from urllib.parse import unquote, urlsplit

from resources.lib import hosters, http, kodi

_PARTIAL = {
    'X-Inertia': 'true',
    'X-Inertia-Partial-Component': 'files/mirror/video',
    'X-Inertia-Partial-Data': 'streams',
    'Accept': 'text/html, application/xhtml+xml',
}


def is_locker(driver, link=''):
    """هوستر محجوب (ملفات مدفوعة/كابتشا أو Cloudflare): hosters.py هو المرجع."""
    return hosters.is_blocked(link, driver)


def is_megamax_download(url):
    return bool(re.match(r'^https?://[^/]+/download/[\w-]+/?$', url or ''))


def is_megamax(url):
    """رابط /iframe/<id> من أي دومين MegaMax (الدومين بيتغير، فبنعتمد على الشكل)."""
    return bool(re.match(r'^https?://[^/]+/iframe/[\w-]+/?$', url or ''))


def _version(page):
    """نسخة الـInertia من <script data-page="app">."""
    m = re.search(r'data-page="app"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        return ''
    raw = m.group(1).strip()
    try:
        return json.loads(raw if raw.startswith('{') else unescape(raw)).get('version', '')
    except ValueError:
        v = re.search(r'"version"\s*:\s*"([^"]+)"', unescape(raw))
        return v.group(1) if v else ''


def _abs(link):
    link = unescape(link or '').strip()
    return 'https:' + link if link.startswith('//') else link


def parse_streams(text):
    """JSON الـInertia -> [(جودة، driver، رابط)] بالترتيب اللي الموقع بيدّيه."""
    try:
        data = json.loads(text)['props']['streams']['data']
    except (ValueError, KeyError, TypeError):
        return []
    out = []
    for row in data or []:
        for m in row.get('mirrors') or []:
            link = _abs(m.get('link'))
            if link:
                out.append((row.get('label', ''), m.get('driver', ''), link))
    return out


def mirrors(iframe_url, referer=''):
    """[(جودة، driver، رابط)] من صفحة MegaMax. [] لو فشل (واللوج بيقول ليه)."""
    host = urlsplit(iframe_url).netloc
    try:
        page = http.fetch(iframe_url, referer=referer, headers={'Accept-Encoding': 'gzip'})
        version = _version(page)
        if not version:
            kodi.log_error('megamax: no Inertia version on %s' % host)
            return []
        headers = dict(_PARTIAL, **{'X-Inertia-Version': version, 'Accept-Encoding': 'gzip'})
        text = http.fetch(iframe_url, referer=iframe_url, headers=headers)
    except http.FetchError as e:
        kodi.log_error('megamax: request failed on %s (%s)' % (host, e))
        return []
    found = parse_streams(text)
    kodi.log('megamax: %d mirrors from %s' % (len(found), host))
    return found


def _xsrf():
    """توكن Laravel من كوكي XSRF-TOKEN اللي الصفحة حطته (لازم في طلب POST)."""
    for c in http._jar:
        if c.name == 'XSRF-TOKEN':
            return unquote(c.value)
    return ''


def parse_attachments(page):
    """[(hashId, label)] من data-page في صفحة التحميل."""
    m = re.search(r'data-page="app"[^>]*>(.*?)</script>', page, re.S)
    if not m:
        return []
    raw = m.group(1).strip()
    try:
        data = json.loads(raw if raw.startswith('{') else unescape(raw))
        return [(a['hashId'], a.get('label', '')) for a in data['props'].get('attachments') or []]
    except (ValueError, KeyError, TypeError):
        return []


def parse_download(text):
    """JSON الـInertia بتاع POST attach -> [(جودة، driver، رابط)]."""
    try:
        data = json.loads(text)['props']['download']['data']
    except (ValueError, KeyError, TypeError):
        return []
    return [(data.get('label', ''), m.get('driver', ''), _abs(m.get('link'))) for m in data.get('mirrors') or [] if m.get('link')]


def downloads(download_url, referer=''):
    """روابط التحميل من صفحة /download/ID (طلب لكل جودة). لينك الإعلانات (shortlink) بنتجاهله."""
    host = urlsplit(download_url).netloc
    out = []
    try:
        page = http.fetch(download_url, referer=referer, headers={'Accept-Encoding': 'gzip'})
        version = _version(page)
        attach = parse_attachments(page)
        if not version or not attach:
            kodi.log_error('megamax: no download data on %s' % host)
            return []
        for hash_id, _label in attach:
            headers = {'X-Inertia': 'true', 'X-Inertia-Version': version, 'X-Inertia-Partial-Component': 'files/mirror/download',
                       'X-Inertia-Partial-Data': 'download', 'X-XSRF-TOKEN': _xsrf(), 'Accept': 'text/html, application/xhtml+xml',
                       'Accept-Encoding': 'gzip'}
            out += parse_download(http.fetch(download_url, post={'attach': hash_id}, ajax=True, referer=download_url, headers=headers))
    except http.FetchError as e:
        kodi.log_error('megamax: download request failed on %s (%s)' % (host, e))
    kodi.log('megamax: %d download mirrors from %s' % (len(out), host))
    return out
