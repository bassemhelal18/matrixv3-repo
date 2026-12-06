# -*- coding: utf-8 -*-
"""multiup.py - صفحة multiup.io: قايمة ميرورز (مفيش كابتشا). بنقرأ القايمة ونرجّع روابط الهوستات؛ اللي بيشتغل منها (زي mixdrop) بيتعرض.
multiup.io mirror list: GET the file page, POST its mirror form, read the host links. No captcha handling, no bypass.
"""
import re
from html import unescape
from urllib.parse import urljoin, urlsplit

from resources.lib import http, kodi


def form_action(html, base):
    m = re.search(r'<form action="(/[^"]*/mirror/[^"]+)" method="post"', html)
    return urljoin(base, unescape(m.group(1))) if m else ''


def mirrors(html):
    """[(اسم الهوست، رابط)] من أزرار القايمة (nameHost + link)."""
    out, seen = [], set()
    for tag in re.findall(r'<a [^>]*\bnameHost="[^"]+"[^>]*>', html, re.I):
        host = re.search(r'nameHost="([^"]+)"', tag, re.I)
        link = re.search(r'\blink="([^"]+)"', tag)
        if host and link:
            url = unescape(link.group(1))
            if url.startswith('http') and url not in seen:
                seen.add(url)
                out.append((unescape(host.group(1)), url))
    return out


def expand(url, fetch=None, post=None):
    """رابط multiup -> [(host, link)]. [] لو الصفحة اتغيرت (واللوج بيقول)."""
    fetch = fetch or (lambda u, **kw: http.fetch(u, **kw))
    post = post or (lambda u, ref: http.fetch(u, post={'x': '1'}, referer=ref))
    try:
        page = fetch(url, referer=url)
        action = form_action(page, url)
        if not action or urlsplit(action).netloc != urlsplit(url).netloc:
            kodi.log_error('multiup: no mirror form on the page (len=%d)' % len(page))
            return []
        found = mirrors(post(action, url))
        kodi.log('multiup: %d mirror hosts (%s)' % (len(found), ','.join(h for h, _ in found)[:120]))
        return found
    except http.FetchError as e:
        kodi.log_error('multiup: request failed (%s)' % e)
        return []
