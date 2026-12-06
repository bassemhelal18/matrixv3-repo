# -*- coding: utf-8 -*-
"""hosters.py - قايمة الهوستات اللي مش هتشتغل: بتتشال من قايمة السيرفرات (مفيش زحمة).
Shared blocklist. A hoster that cannot work (no way to play it) is hidden from the server list:
  (byse and doodstream are NOT blocked: the user wants them listed, ResolveURL may open them on his device.)
  - file lockers (rapidgator, nitroflare, send.cm, vikingfile, ...): paid account, waiting or captcha.
Edit BLOCKED to unblock one. Matching is by host text or by the site's own driver name.
"""
import re
from urllib.parse import urlsplit

from resources.lib import kodi

# جزء من اسم الدومين أو اسم الـdriver
BLOCKED = (
    'rapidgator', 'nitroflare', 'send.cm', 'vikingfile', 'ddownload', '1fichier', 'katfile', 'turbobit', 'mega.nz', 'usersdrive', 'frdl.io', 'forafile', 'gofile', 'fast-down', 'clicknupload', 'megaup',
)
DRIVERS = ('rapidgator', 'nitroflare', 'send', 'vikingfile', 'ddownload', '1fichier', 'katfile', 'turbobit', 'mega', 'usersdrive', 'frdl', 'forafile', 'gofile', 'fast-down', 'clicknupload', 'megaup')


def is_blocked(url='', driver=''):
    host = urlsplit((url or '').split('$$')[0]).netloc.lower()
    d = (driver or '').lower()
    return d in DRIVERS or any(b in host for b in BLOCKED)


def keep(servers, name_of=None):
    """[(label, kind, link)] بدون المحجوب. name_of(server) -> اسم driver اختياري. بيسجّل العدد في اللوج."""
    out = [s for s in servers if not is_blocked(s[2], name_of(s) if name_of else '')]
    if len(out) != len(servers):
        kodi.log('hosters: hid %d blocked servers (file lockers)' % (len(servers) - len(out)))
    return out


# مشغلات فيديو معروفة تشتغل في الغالب تيجي الأول؛ byse/doodstream في الآخر (قرار المستخدم)؛ الباقي بينهم بنفس الترتيب
PREFER = ('anafast', 'vidspeed', 'uqload', 'voe', 'streamtape', 'mixdrop', 'filemoon', 'hanerix', 'vidoba', 'turboembed', 'govid', 'uppom', 'vidtube')
LAST = ('byse', 'dood')


def order(servers):
    """[(label, kind, link)] -> نفس القايمة بترتيب: المفضّلة، الباقي، byse/dood. ثابت (stable)."""
    def rank(s):
        host = urlsplit((s[2] or '').split('$$')[0].split('|')[0]).netloc.lower()
        if any(k in host for k in LAST):
            return 2
        return 0 if any(k in host for k in PREFER) else 1
    return sorted(servers, key=rank)


# صفحة /d/ID للتحميل غالباً مش بتتحل؛ شكل الـ embed هو اللي بيتحل (savefiles اتأكد على جهازه: /e/ID). بنجرّب الأشكال بالترتيب وبعدين الأصلي.
EMBED_FORMS = {
    'savefiles': ('/e/%s',),
    'uqload': ('/embed-%s.html',),
    'vidoba': ('/embed-%s.html', '/e/%s'),
    'vidspeeds': ('/embed-%s.html', '/e/%s'),
    'anafast': ('/embed-%s.html', '/e/%s'),
    'hanerix': ('/e/%s',),
    'fastvid': ('/v/%s',),  # /d/ صفحة تحميل، /e/ و /embed- بيدّوا 404؛ /v/ هو المشغل (EarnVids)
}


def embed_forms(url):
    """رابط /d/ID(.html) -> [أشكال embed بنفس الـ$$referer]. [] لو الهوست مش في القايمة أو الرابط مش /d/."""
    base, sep, ref = url.partition('$$')
    p = urlsplit(base)
    m = re.fullmatch(r'/d/([A-Za-z0-9]+)(?:\.html)?', p.path)
    if not m:
        return []
    for host, forms in EMBED_FORMS.items():
        if host in p.netloc.lower():
            return ['%s://%s%s%s%s' % (p.scheme, p.netloc, f % m.group(1), sep, ref) for f in forms]
    return []


def embed_form(url):
    forms = embed_forms(url)
    return forms[0] if forms else ''


def diag_locked(url):
    """للهوستات المخفية اللي المستخدم بيقول بتشتغل عنده (savefiles): سطر لوج واحد بيقول الصفحة رجّعت إيه، من غير توكنز ولا تخطي."""
    if 'savefiles' not in url:
        return
    try:
        from resources.lib import http
        html = http.fetch(url, referer=url)
        title = re.search(r'<title>(.*?)</title>', html, re.S)
        kodi.log('hosters diag savefiles: len=%d title=%s form_op=%s sources=%s' % (
            len(html), (title.group(1).strip()[:50] if title else '-'), bool(re.search(r'name="op" value="download', html)),
            bool(re.search(r'\.(?:mp4|m3u8)', html))))
    except Exception as e:
        kodi.log('hosters diag savefiles: fetch failed (%s)' % str(e)[:80])
