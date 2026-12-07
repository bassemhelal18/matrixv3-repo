# -*- coding: utf-8 -*-
"""http.py - معالج الطلبات الجديد (بديل cRequestHandler القديم).
The new request handler. One function for every site:
    html = fetch('https://m.myseed.tv/category/...', referer=..., cache_minutes=60)
    html = fetch(url, post={'csrf_token': t, 'post_id': i}, ajax=True)
Uses urllib only (no extra dependencies), keeps a small disk cache in the
addon profile, and raises FetchError with a clear reason on failure.
"""
import hashlib
import os
import time
from http.cookiejar import LWPCookieJar
from urllib.request import Request, build_opener, HTTPCookieProcessor
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

from resources.lib import kodi, logsafe, pubdns

pubdns.install()  # لفيفة getaddrinfo: بتقرأ إعداد الـ DNS عند كل نداء (أثر فوري، مفيش فعل لو النظام)

UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:66.0) '
      'Gecko/20100101 Firefox/66.0')
# بعض المواقع العربية بتحظر كل حاجة غير موبايل؛ الـ UA ده بتاع V2 ومجرّب.
IOS_UA = ('Mozilla/5.0 (iPhone; CPU iPhone OS 13_3 like Mac OS X) '
          'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/13.0.4 '
          'Mobile/15E148 Safari/604.1')

_jar = LWPCookieJar()
_opener = build_opener(HTTPCookieProcessor(_jar))
_jar_loaded = set()


def _cookie_file(name):
    return os.path.join(kodi.profile_path(), 'cookies-%s.txt' % name)


def _load_cookies(name):
    """كوكيز الموقع المحفوظة (اللي الموقع نفسه بعتها) تتحمّل مرة واحدة في الجلسة."""
    if name in _jar_loaded:
        return
    _jar_loaded.add(name)
    try:
        _jar.load(_cookie_file(name), ignore_discard=True, ignore_expires=True)
    except Exception:
        pass


def _save_cookies(name):
    try:
        _jar.save(_cookie_file(name), ignore_discard=True, ignore_expires=True)
    except Exception:
        pass


class FetchError(Exception):
    """فشل تحميل صفحة: يحمل الرابط والسبب."""

    def __init__(self, url, reason, detail=''):
        super(FetchError, self).__init__('%s -> %s' % (url, reason))
        self.url = url
        self.reason = reason
        self.detail = detail  # هيدرز الرد المهمة للتشخيص (cf-mitigated, server, cf-ray)


def _cache_file(url, post):
    key = hashlib.sha1((url + repr(sorted((post or {}).items()))).encode('utf-8')).hexdigest()
    d = os.path.join(kodi.profile_path(), 'cache')
    if not os.path.isdir(d):
        os.makedirs(d)
    return os.path.join(d, key + '.html')


def clear_cache():
    """يمسح كاش الصفحات المحفوظ على الجهاز (زرار الإعدادات). يرجع عدد الملفات اللي اتمسحت."""
    d = os.path.join(kodi.profile_path(), 'cache')
    n = 0
    try:
        for f in os.listdir(d):
            if f.endswith('.html'):
                os.remove(os.path.join(d, f))
                n += 1
    except OSError:
        pass
    kodi.log('http: cache cleared, %d files' % n)
    return n


_SAFE = "%/:?=&!+$,;@#[]()*'~-._"


def safe_url(url):
    """يشفّر أي حرف عربي/مسافة في الرابط (UTF-8) ويسيب الـ %XX الموجودة. من غير كده urllib بيرمي ascii codec / control characters."""
    from urllib.parse import quote
    return quote(url.strip(), safe=_SAFE) if url else url


# ---------- تخطي سريع للموقع اللي رد بفحص Cloudflare (من غير حل ولا تحايل) ----------
COOLDOWN = 600  # ثواني: موقع رد بفحص Cloudflare بنسيبه في البحث العام / Auto
fast_skip = [False]  # البحث العام و Auto بيشغّلوها؛ تصفح موقع واحد بيجرّب عادي
_cool = {}


def _host(url):
    from urllib.parse import urlsplit
    return urlsplit(url).netloc.lower()


def _cool_file():
    return os.path.join(kodi.profile_path(), 'challenge.json')


def _cool_load():
    import json
    try:
        with open(_cool_file(), encoding='utf-8') as f:
            for h, t in json.load(f).items():
                _cool[h] = max(t, _cool.get(h, 0))
    except (OSError, ValueError):
        pass


def is_challenge(err):
    return 'cf-mitigated=challenge' in (getattr(err, 'detail', '') or '')


def mark_challenge(host):
    import json
    _cool[host] = time.time()
    try:
        with open(_cool_file(), 'w', encoding='utf-8') as f:
            json.dump(_cool, f)
    except OSError:
        pass


def cooling(host):
    """الموقع رد بفحص من أقل من COOLDOWN ثانية؟"""
    _cool_load()
    return time.time() - _cool.get(host, 0) < COOLDOWN


def alternates(host):
    """نطاقات بديلة (إعداد اختياري، فاضي كافتراضي) للموقع اللي نطاقه = host."""
    from resources.lib import sitecfg
    host = host.lower()
    for s in sitecfg.SITES:
        if sitecfg.domain(s['id']).lower() == host:
            raw = kodi.setting('plugin_%s.alt' % s['id'], '')
            return [d for d in (sitecfg.clean_domain(x, '') for x in raw.replace(';', ',').split(',')) if d and d.lower() != host]
    return []


def fetch(url, *args, **kw):
    """يحمّل صفحة ويرجع نصها. يرمي FetchError عند الفشل. مفيش حل فحص ولا تقليد.
    فحص Cloudflare: الموقع بيتسجّل 10 دقايق (في البحث العام / Auto بيتخطّى بسرعة)، والنطاقات البديلة (لو متسجلة) بتتجرّب."""
    from urllib.parse import urlsplit
    host = _host(url)
    alts = alternates(host)
    if fast_skip[0] and cooling(host) and not alts:
        kodi.log('http: %s skipped (Cloudflare challenge in the last %d min)' % (host, COOLDOWN // 60))
        raise FetchError(url, 'skipped (challenge cooldown)')
    try:
        return _fetch(url, *args, **kw)
    except FetchError as e:
        challenge = is_challenge(e)
        if challenge:
            mark_challenge(host)
        if not (challenge or 'HTTP' not in e.reason) or not alts:
            raise
        for alt in alts:  # نطاق بديل: نفس الرابط بهوست تاني
            try:
                u = urlsplit(url)._replace(netloc=alt).geturl()
                kodi.log('http: %s refused (%s), trying alternate %s' % (host, e.reason[:40], alt))
                return _fetch(u, *args, **kw)
            except FetchError as e2:
                if is_challenge(e2):
                    mark_challenge(alt)
        raise


def _fetch(url, post=None, referer='', ajax=False, mobile=False,
           cache_minutes=0, timeout=20, headers=None, cookies=''):
    cache_minutes = cache_minutes if cache_minutes >= 0 else 0
    if kodi.setting('cache.enabled', 'true') == 'false':
        cache_minutes = 0
    if cache_minutes:
        path = _cache_file(url, post)
        if os.path.exists(path) and (time.time() - os.path.getmtime(path)) < cache_minutes * 60:
            with open(path, encoding='utf-8') as f:
                cached = f.read()
            kodi.trace('http cache hit bytes=%d url=%s' % (len(cached), url))
            return cached

    url = safe_url(url)
    headers = dict({'User-Agent': IOS_UA if mobile else UA}, **(headers or {}))
    if referer:
        headers['Referer'] = referer
    for k in ('Referer', 'Origin'):
        if k in headers:
            headers[k] = safe_url(headers[k])
    if cookies:
        _load_cookies(cookies)
    if ajax:
        headers['X-Requested-With'] = 'XMLHttpRequest'
    data = urlencode(post).encode('utf-8') if post else None
    req = Request(url, data=data, headers=headers)
    method = 'POST' if post else 'GET'
    t0 = time.time()
    kodi.trace('http %s %s referer=%s form=%s' % (method, url, logsafe.host_of(referer) or '-', _form_keys(post)))
    try:
        r = _opener.open(req, timeout=timeout)
        status = r.getcode()
        raw = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            import gzip
            raw = gzip.decompress(raw)
        html = raw.decode('utf-8', 'replace')
        kodi.trace('http %s status=%s bytes=%d ms=%d url=%s' % (method, status, len(raw), _ms(t0), url))
    except HTTPError as e:
        kodi.trace('http %s FAILED status=%s ms=%d url=%s %s body=%s' % (
            method, e.code, _ms(t0), url, _diag(e), _err_body(e)))
        raise FetchError(url, 'HTTP %s' % e.code, _diag(e))
    except URLError as e:
        kodi.trace('http %s FAILED ms=%d url=%s reason=%s' % (method, _ms(t0), url, str(e.reason)[:120]))
        raise FetchError(url, str(e.reason))
    except Exception as e:
        kodi.trace('http %s FAILED ms=%d url=%s error=%s' % (method, _ms(t0), url, str(e)[:120]))
        raise FetchError(url, str(e))
    finally:
        if cookies:
            _save_cookies(cookies)

    if cache_minutes:
        try:
            with open(_cache_file(url, post), 'w', encoding='utf-8') as f:
                f.write(html)
        except OSError:
            pass
    return html


def _ms(t0):
    return int((time.time() - t0) * 1000)


def _form_keys(post):
    """أسماء حقول الـPOST بس (من غير قيمها: csrf وغيره)."""
    if not post:
        return '-'
    items = post.items() if hasattr(post, 'items') else post
    return ','.join(str(k) for k, _ in items)


def _err_body(e):
    """أول جزء من صفحة الخطأ (للوج بس): بيفك الـgzip لو موجود، ومنقّى من الأسرار."""
    try:
        raw = e.read(4096)
        if (e.headers.get('Content-Encoding') or '') == 'gzip':
            import zlib
            raw = zlib.decompressobj(16 + zlib.MAX_WBITS).decompress(raw)
        return '"%s"' % logsafe.snippet(raw, 200)
    except Exception:
        return '""'


def _diag(e):
    """سطر تشخيص من هيدرز خطأ HTTP: مين رفض ولأي سبب (من غير محتوى الصفحة)."""
    try:
        h = e.headers
        return 'server=%s cf-mitigated=%s cf-ray=%s' % (h.get('Server', ''), h.get('cf-mitigated', ''), h.get('CF-RAY', ''))
    except Exception:
        return ''


def final_url(url, referer='', mobile=False, timeout=20, cookies=''):
    """يتبع التحويلات ويرجع الرابط النهائي (بدون قراءة الصفحة). '' لو فشل. للمواقع اللي بتحوّل /m/ لهوست خارجي."""
    headers = {'User-Agent': IOS_UA if mobile else UA}
    if referer:
        headers['Referer'] = safe_url(referer)
    if cookies:
        _load_cookies(cookies)
    try:
        r = _opener.open(Request(safe_url(url), headers=headers), timeout=timeout)
        final = r.geturl()
        r.close()
        return final
    except HTTPError as e:
        kodi.log_error('final_url: HTTP %s %s' % (e.code, _diag(e)))
        kodi.trace('final_url status=%s url=%s body=%s' % (e.code, url, _err_body(e)))
    except Exception as e:
        kodi.log_error('final_url: %s' % e)
    finally:
        if cookies:
            _save_cookies(cookies)
    return ''


def fetch_binary(url, timeout=60):
    """ينزّل ملف ثنائي (zip التحديث مثلاً) من غير فك ترميز."""
    req = Request(safe_url(url), headers={'User-Agent': UA})
    try:
        r = _opener.open(req, timeout=timeout)
        raw = r.read()
        if r.headers.get('Content-Encoding') == 'gzip':
            import gzip
            raw = gzip.decompress(raw)
        return raw
    except HTTPError as e:
        raise FetchError(url, 'HTTP %s' % e.code)
    except URLError as e:
        raise FetchError(url, str(e.reason))
    except Exception as e:
        raise FetchError(url, str(e))


SLOW = -1  # السيرفر قبل الاتصال بس ماجابش داتا في المهلة


PROBE_TIMEOUT = 10  # ثواني: فحص قبل التشغيل لازم يكون قصير (Kodi نفسه بيستنى أطول)


def probe(stream, timeout=PROBE_TIMEOUT):
    """فحص رخيص قبل التشغيل: نفس الرابط ونفس الهيدرز اللي Kodi هيبعتها (بعد |)، من غير كوكيز ولا Range،
    وبنقرا أول 64KB بس. بيرجّع كود HTTP (200/206/403/404...)، أو SLOW (-1) لو الداتا ماجاتش في المهلة،
    أو 0 لو مانعرفش (مفيش نت/DNS): ساعتها ماننضمش لحاجة."""
    import urllib.request
    from urllib.error import HTTPError
    from urllib.parse import parse_qsl
    base, _, header = stream.partition('|')
    if not base.lower().startswith('http'):
        return 0
    headers = dict(parse_qsl(header))
    ctx = None
    if headers.pop('verifypeer', '') == 'false':  # زي Kodi: الشهادة مش بتتفحص للهوستات دي
        import ssl
        ctx = ssl._create_unverified_context()
    headers.setdefault('User-Agent', IOS_UA)
    import socket
    t0 = time.time()
    host = logsafe.host_of(base)
    try:
        r = _probe_open(Request(safe_url(base), headers=headers), timeout=timeout, context=ctx)
        code = r.getcode()
        got = len(r.read(65536))  # لازم الداتا تيجي فعلاً، مش بس الهيدرز
        r.close()
        kodi.trace('probe host=%s status=%s bytes=%d ms=%d' % (host, code, got, _ms(t0)))
        return code
    except HTTPError as e:
        kodi.trace('probe host=%s status=%s ms=%d body=%s' % (host, e.code, _ms(t0), _err_body(e)))
        return e.code
    except (socket.timeout, TimeoutError):
        kodi.trace('probe host=%s result=no data in time ms=%d' % (host, _ms(t0)))
        return SLOW
    except URLError as e:
        reason = getattr(e, 'reason', None)
        kodi.trace('probe host=%s failed ms=%d reason=%s' % (host, _ms(t0), str(reason)[:100]))
        return SLOW if isinstance(reason, (socket.timeout, TimeoutError)) else 0
    except Exception as e:
        kodi.trace('probe host=%s failed ms=%d error=%s' % (host, _ms(t0), str(e)[:100]))
        return 0


def refused(code):
    """نتيجة probe بتقول إن السيرفر مش هيفتح الفيديو: مفيش اتصال (0)، داتا متأخرة (SLOW)، أو رفض/خطأ (4xx/5xx)."""
    return not code or code < 0 or code >= 400


def _probe_open(req, timeout=8, context=None):
    import urllib.request
    return urllib.request.urlopen(req, timeout=timeout, context=context)
