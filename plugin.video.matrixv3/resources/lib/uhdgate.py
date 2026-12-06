# -*- coding: utf-8 -*-
"""uhdgate.py - سلسلة روابط UHDMovies (نفس تدفق MatrixV2 بالظبط، الأسلوب البطيء القديم).
The UHDMovies link chain, ported from MatrixV2 (sites/uhdmovies.py). It only follows the
site's OWN pages: waits out their timers, replays their forms, reads the next link.
No Cloudflare solving, no captcha solving, no stealth. Every hop is pinned to a known host.

  title button (en.thenaukriadda.in/?sid=..)
    -> form#lp-land (POST) -> form#lp-s1-form + timer N s (wait, POST)
    -> dur=N + a cookie the page sets (set it, wait N s) -> setAttribute('href', ..lp_go=..)
    -> page that redirects to driveseed.org/r?key=..  (wait its delay)
    -> driveseed.org .. /file/<id> -> /zfile/<id> : direct .mkv on workers.dev (+ /wfile/<id>)
A hop that changes shape (host, timer > 30 s, missing form) stops the chain: the link is skipped.
"""
import json
import re
import time
from html import unescape
from http.cookiejar import Cookie, CookieJar
from urllib.error import URLError
from urllib.parse import quote, quote_plus, urlencode, urljoin, urlsplit
from urllib.request import HTTPCookieProcessor, Request, build_opener

from resources.lib import kodi

GATE_HOST = 'en.thenaukriadda.in'
FILE_HOSTS = ('driveseed.org', 'driveleech.org')
MAX_WAIT = 30  # ثواني: أقصى عداد نقبله
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) '
      'Chrome/124.0.0.0 Safari/537.36')


class GateError(Exception):
    """السلسلة اتغيرت أو فشلت: الرابط ده بيتسكب."""


class Session(object):
    """جلسة بسيطة: كوكيز + get/post. fetch(method, url, data, headers) -> (final_url, text). بتتبدل في الاختبار."""

    def __init__(self):
        self.jar = CookieJar()
        self._opener = build_opener(HTTPCookieProcessor(self.jar))

    def fetch(self, method, url, data=None, headers=None):
        h = {'User-Agent': UA, 'Accept': 'text/html,application/xhtml+xml,*/*;q=0.8', 'Accept-Language': 'en-US,en;q=0.9'}
        h.update(headers or {})
        body = urlencode(data).encode('utf-8') if data is not None else None
        try:
            r = self._opener.open(Request(url, data=body, headers=h, method=method), timeout=20)
            return r.geturl(), r.read().decode('utf-8', 'replace')
        except (URLError, OSError, ValueError) as e:
            raise GateError('request failed: %s' % e)

    def set_cookie(self, name, value, domain):
        self.jar.set_cookie(Cookie(0, name, value, None, False, domain, True, False, '/', True, False, None, False, None, None, {}))


def _host(url):
    return urlsplit(url).netloc.lower()


def _form(html, form_id):
    """(action, {name: value}) من <form id=..> أو None."""
    m = re.search(r'<form\b[^>]*\bid=["\']%s["\'][^>]*>(.*?)</form>' % re.escape(form_id), html, re.S)
    if not m:
        return None
    tag = re.search(r'<form\b[^>]*\bid=["\']%s["\'][^>]*>' % re.escape(form_id), html).group(0)
    action = re.search(r'action=["\']([^"\']*)["\']', tag)
    fields = {}
    for inp in re.findall(r'<input\b[^>]*>', m.group(1)):
        n = re.search(r'name=["\']([^"\']+)["\']', inp)
        if n:
            v = re.search(r'value=["\']([^"\']*)["\']', inp)
            fields[unescape(n.group(1))] = unescape(v.group(1)) if v else ''
    return (unescape(action.group(1)) if action else ''), fields


def _page_one(session, link, sleep):
    """الخطوة 1+2: صفحة الـlanding ثم نموذج العداد. يرجع (action_url, fields, referer)."""
    url, html = session.fetch('GET', link)
    if _host(url) != GATE_HOST:
        raise GateError('unknown link intermediary')
    land = _form(html, 'lp-land')
    if not land:
        raise GateError('no landing form')
    action = urljoin(url, land[0])
    if _host(action) != GATE_HOST:
        raise GateError('unknown landing target')
    url2, html2 = session.fetch('POST', action, land[1], {'Referer': url})
    form = _form(html2, 'lp-s1-form')
    timer = re.search(r'id=["\']lp-timer-s1["\'][^>]*>\s*(\d+)\s*<', html2)
    if not form or not timer:
        raise GateError('changed continuation form')
    action2 = urljoin(url2, form[0])
    wait = int(timer.group(1))
    if _host(action2) != GATE_HOST or not 0 <= wait <= MAX_WAIT:
        raise GateError('changed continuation form')
    sleep(wait)
    return action2, form[1], url2


def _link_page(session, action, fields, referer, sleep):
    """الخطوة 3: POST تاني، كوكي الصفحة، عداد dur، وبعدين رابط lp_go."""
    _url, text = session.fetch('POST', action, fields, {'Referer': referer})
    dur = re.search(r'\bdur\s*=\s*(\d+)', text)
    ck = re.search(r'\bsc\(("(?:[^"\\]|\\.)*"),("(?:[^"\\]|\\.)*"),60\)', text)
    if not dur or not ck or not 0 <= int(dur.group(1)) <= MAX_WAIT:
        raise GateError('changed link generation')
    name, value = json.loads(ck.group(1)), json.loads(ck.group(2))
    if not re.fullmatch(r'lp-[a-zA-Z0-9]+', name):
        raise GateError('changed routing data')
    session.set_cookie(name, value, GATE_HOST)
    sleep(int(dur.group(1)))
    return text


def lp_go_url(text):
    """رابط setAttribute('href', ..lp_go=..) على نفس الدومين فقط. '' لو مش موجود."""
    m = re.search(r"setAttribute\('href',\s*(\"(?:[^\"\\]|\\.)*\")\)", text or '')
    if m:
        try:
            u = json.loads(m.group(1))
        except ValueError:
            return ''
        p = urlsplit(u)
        if p.scheme == 'https' and p.netloc == GATE_HOST and p.query.startswith('lp_go='):
            return u
    return ''


def redirect_target(html, sleep):
    """صفحة التحويل -> رابط driveseed/driveleech (https فقط). None لو شكلها اتغير."""
    m = re.search(r'<meta\s+http-equiv="refresh"\s+content="0;url=(.*?)"\s*/?>', html or '')
    if m:
        url = unescape(m.group(1))
    else:
        m = re.search(r'window\.location\.replace\(("(?:[^"\\]|\\.)*")\);\},(\d+)\)', html or '')
        if not m or int(m.group(2)) > 30000:
            return None
        sleep(int(m.group(2)) / 1000.0)
        try:
            url = json.loads(m.group(1))
        except ValueError:
            return None
    p = urlsplit(url)
    return url if p.scheme == 'https' and p.netloc in FILE_HOSTS else None


def file_id(html):
    m = re.search(r'/file/([a-zA-Z0-9]+)', html or '')
    return m.group(1) if m else None


RES_RE = r'(?:2160p|1440p|1080p|720p|576p|540p|480p|360p|4K)'


def parse_zfile(html):
    """صفحة zfile -> (الجودة/الاسم، رابط mkv) أو (None, None). أي جودة (480p/576p/4K كمان)، مش بس 2160/1080/720."""
    q = re.search(r'<meta property="og:title" content="(?:Download\s+)?(.*?)\.mkv(?:\s*-\s*([\d.,]+\s*[KMG]B))?.*?"\s*/?>', html or '', re.S)
    if not q:
        return None, None
    link = re.search(r'class="text-center">.*?<a href="([^"]+\.mkv)["]', html, re.S) or \
        re.search(r'iframe id.*?src=".*?link=([^"]+\.mkv)"', html, re.S)
    if not link:
        return None, None
    full = unescape(q.group(1)).strip()
    r = re.search(RES_RE, full, re.I)
    name = full[r.start():] if r else full
    if q.group(2):
        name = '%s [%s]' % (name, q.group(2).replace(' ', ''))
    return name, unescape(link.group(1)).strip().replace(' ', '.')


def parse_wfile_next(html):
    m = re.search(r'href="(/w.*?)" class="btn btn-outline-info"', html or '')
    return m.group(1) if m else ''


def parse_wfile_final(html):
    """الصفحة الأخيرة بتاعة wfile: أول رابط download بيخلص بـ .mkv (من غير driveleech)."""
    for m in re.finditer(r'''download.*?href=["'](https.*?\.mkv)["']''', html or '', re.S):
        u = m.group(1).strip()
        if 'https://driveleech.org' not in u:
            return u.replace(' ', '.')
    return None


def headers_suffix(url):
    """زي getheader في V2: User-Agent + Referer + Origin على دومين الملف."""
    host = _host(url)
    h = [('User-Agent', UA), ('Referer', 'https://%s/' % host), ('Origin', 'https://%s' % host)]
    return '|' + '&'.join('%s=%s' % (k, quote_plus(v)) for k, v in h)


def play_url(url):
    """رابط mkv + هيدرز Kodi (بعد |). الرابط بيتـquote زي V2."""
    return quote(url, '/:=&?') + headers_suffix(url)


def resolve(link, session=None, sleep=time.sleep):
    """رابط زرار واحد -> [(اسم/جودة، رابط تشغيل)]. [] لو السلسلة فشلت (واللوج بيقول ليه، من غير توكنز)."""
    session = session or Session()
    try:
        action, fields, ref = _page_one(session, link, sleep)
        kodi.log('uhdgate: hop 1-2 ok (landing + timer form)')
        text = _link_page(session, action, fields, ref, sleep)
        go = lp_go_url(text)
        if not go:
            raise GateError('no lp_go link')
        kodi.log('uhdgate: hop 3 ok (link page, lp_go found)')
        _u, page = session.fetch('GET', go, None, {'Referer': action})
        target = redirect_target(page, sleep)
        if not target:
            raise GateError('unknown redirect target')
        kodi.log('uhdgate: hop 4 ok (redirect to %s)' % _host(target))
        _u, drive = session.fetch('GET', target, None, {'Referer': 'https://driveleech.org/', 'Origin': 'https://driveleech.org'})
        fid = file_id(drive)
        if not fid:
            raise GateError('no file id')
        kodi.log('uhdgate: hop 5 ok (file id found)')
        out = []
        _u, z = session.fetch('GET', 'https://driveseed.org/zfile/%s' % fid, None,
                              {'Referer': 'https://driveseed.org/file/%s' % fid, 'Origin': 'https://driveseed.org'})
        name, mkv = parse_zfile(z)
        kodi.log('uhdgate: zfile %s' % ('mkv found' if mkv else 'no mkv in page'))
        if mkv:
            out.append((name, play_url(mkv)))
        _u, w = session.fetch('GET', 'https://driveseed.org/wfile/%s' % fid, None, {'Referer': 'https://driveseed.org/', 'Origin': 'https://driveseed.org'})
        wname, _unused = parse_zfile(w)
        nxt = parse_wfile_next(w)
        if wname and nxt:
            _u, last = session.fetch('GET', 'https://driveseed.org' + nxt, None, {'Referer': 'https://driveseed.org/', 'Origin': 'https://driveseed.org'})
            final = parse_wfile_final(last)
            kodi.log('uhdgate: wfile %s' % ('mkv found' if final else 'no mkv in last page'))
            if final:
                out.append((wname, play_url(final)))
        else:
            kodi.log('uhdgate: wfile page has no next step')
        kodi.log('uhdgate: %d links from one button' % len(out))
        return out
    except GateError as e:
        kodi.log_error('uhdgate: chain stopped (%s)' % e)
        return []
