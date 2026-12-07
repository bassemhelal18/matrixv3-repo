# -*- coding: utf-8 -*-
"""fallback.py - محلل V3 العام: آخر احتياطي لما مفيش محلل للهوستر.
V3's own last-resort resolver ("matrixv3 resolve"). It runs only when the
V3 pack AND ResolveURL both gave nothing. It does three plain things:
  1. download the embed page (with the embed's own origin as Referer),
  2. un-pack the classic Dean-Edwards "p,a,c,k,e,d" script if the page uses it
     (that is only a text decoder, no JavaScript runs),
  3. read a direct video link (m3u8 / mp4) from the player config
     (jwplayer file:/sources:, <source src>, plain "file":"..." JSON).
It follows ONE nested iframe if the page has no link itself.
It does NOT: run JavaScript, solve captchas or Cloudflare checks, handle
tokens built by page scripts (e.g. Streamtape's, Doodstream's), DRM or
IP-bound links that fail on another IP. Those hosts return '' here.
"""
import re
from html import unescape
from urllib.parse import quote, urljoin, urlsplit

from resources.lib import http, kodi

MEDIA_EXT = ('.m3u8', '.mp4', '.mkv', '.webm')
_BAD_WORDS = ('thumb', 'sprite', 'preview', 'poster', '.vtt', '.srt', '.jpg', '.png', '.gif', '.css', '.js?')


def _fetch(url, referer=''):
    try:
        return http.fetch(url, referer=referer)
    except http.FetchError:
        return ''


def _base_n(num, base):
    """رقم بأساس 2..62 زي ما الـpacker بيكتبه."""
    digits = '0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ'
    out = ''
    while True:
        out = digits[num % base] + out
        num //= base
        if not num:
            return out


def unpack(html):
    """يفك كل سكريبتات eval(function(p,a,c,k,e,d)...) ويرجّع النص الناتج مضاف للصفحة."""
    out = []
    for m in re.finditer(r"\}\('((?:[^'\\]|\\.)*)',\s*(\d+),\s*(\d+),\s*'((?:[^'\\]|\\.)*)'\.split\('\|'\)", html, re.S):
        payload, base, count, words = m.group(1), int(m.group(2)), int(m.group(3)), m.group(4).split('|')
        if base < 2 or base > 62:
            continue
        table = {}
        for i in range(count):
            table[_base_n(i, base)] = words[i] if i < len(words) and words[i] else _base_n(i, base)
        text = re.sub(r'\b\w+\b', lambda w: table.get(w.group(0), w.group(0)), payload)
        out.append(text.replace("\\'", "'").replace('\\\\', '\\'))
    return '\n'.join(out)


def _score(link):
    """ترتيب: m3u8 الأول (جودات تلقائية)، وبعدها mp4. الأعلى رقم الأحسن."""
    low = link.lower().split('?')[0]
    return 2 if low.endswith('.m3u8') else 1 if low.endswith('.mp4') else 0


def links_in(text):
    """كل الروابط المباشرة المحتملة في نص (من غير صور/ترجمة)."""
    found = []
    patterns = (
        r'''(?:file|src|source)["']?\s*[:=]\s*["']([^"']+)["']''',
        r'''<source[^>]+src=["']([^"']+)["']''',
        r'''["'](https?:?//[^"'\s]+?\.(?:m3u8|mp4)(?:\?[^"'\s]*)?)["']''',
    )
    for pat in patterns:
        for raw in re.findall(pat, text):
            link = unescape(raw).replace('\\/', '/').strip()
            if link.startswith('//'):
                link = 'https:' + link
            low = link.lower()
            if not low.startswith('http') or any(w in low for w in _BAD_WORDS):
                continue
            if not any(e in low.split('?')[0] for e in MEDIA_EXT):
                continue
            if link not in found:
                found.append(link)
    return sorted(found, key=_score, reverse=True)


ORIGIN_HOSTS = ('vidtube',)  # الهوستات دي المتصفح بيبعت لها Origin زي الـReferer (الفيديو بيتفتح بيه)


def play_headers(origin):
    """هيدرز التشغيل بعد |: User-Agent + Referer (صفحة الهوست). Origin معاها للهوستات اللي في ORIGIN_HOSTS."""
    h = '|User-Agent=' + quote(http.UA, safe='') + '&Referer=' + quote(origin, safe='')
    if any(w in origin for w in ORIGIN_HOSTS):
        # verifypeer=false: الـplayer مابيفحصش شهادة السيرفر للهوستات دي (زي resolvers.py وhttp.probe)
        h += '&verifypeer=false&Origin=' + quote(origin, safe='')
    return h


def _first_open(links, headers):
    """أول رابط الفحص ماترفضهوش (مش SSL/اتصال/404...)، أو '' لو كلهم رفضوا."""
    for link in links:
        if not http.refused(http.probe(link + headers)):
            return link
    return ''


def resolve(url, fetch=None, _depth=0):
    """يرجّع رابط تشغيل (مع Referer/UA) أو '' لو الصفحة مش من النوع ده. بيعدّي من غير ما يرمي خطأ."""
    fetch = fetch or _fetch
    try:
        referer = ''
        if '$$' in url:
            url, referer = url.split('$$', 1)
        if not url.startswith('http'):
            return ''
        origin = '%s://%s/' % (urlsplit(url).scheme, urlsplit(url).netloc)
        page = fetch(url, referer or origin)
        if not page or 'Just a moment' in page[:3000]:
            kodi.log('fallback: no usable page for %s' % urlsplit(url).netloc)
            return ''
        text = page + '\n' + unpack(page)
        found = links_in(text)
        if not found and _depth == 0:  # iframe واحد جوه الصفحة
            frame = re.search(r'<iframe[^>]+src=["\']([^"\']+)["\']', page, re.I)
            if frame:
                return resolve(urljoin(url, unescape(frame.group(1))) + ('$$' + referer if referer else ''), fetch, 1)
        if not found:
            kodi.log('fallback: no direct link on %s' % urlsplit(url).netloc)
            return ''
        headers = play_headers(origin)
        # أكتر من رابط في الصفحة: أول واحد بيفتح قبل التشغيل بياخد (لو كلهم رفضوا: الأول زي قبل كده)
        pick = (_first_open(found[:3], headers) if len(found) > 1 else '') or found[0]
        kodi.log('fallback: V3 resolve handled %s' % urlsplit(url).netloc)
        return pick + headers
    except Exception as e:
        kodi.log_error('fallback failed: %s' % e)
        return ''
