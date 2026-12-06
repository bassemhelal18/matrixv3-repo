# -*- coding: utf-8 -*-
"""resolve.py - ترتيب الحل: حزمة V3 أولاً، ثم ResolveURL، وآخر احتياطي محلل V3 العام.
Resolution order, confirmed by the user: if a hoster exists in both
ResolveURL and V3's pack, the V3 pack runs FIRST; ResolveURL is fallback.
"""
from urllib.parse import urlsplit

import time

from resources.lib import fallback, hosters, kodi, logsafe, resolvers


def _safe(url):
    """scheme://host/path بس (من غير query ولا fragment: مفيش توكن ولا كوكي في اللوج)."""
    u = urlsplit(url)
    return '%s://%s%s' % (u.scheme, u.netloc, u.path)


def resolve_stream(url, quiet=False):
    """يرجع رابط التشغيل النهائي أو '' عند الفشل. quiet=True: من غير سطر UNRESOLVED (المحاولة الأولى قبل إعادة بـReferer)."""
    t0 = time.time()
    link = _resolve_stream(url, quiet)
    kodi.trace('resolve host=%s ok=%s stream_host=%s ms=%d' % (
        logsafe.host_of(url.split('$$')[0]), bool(link), logsafe.host_of(link) if link else '-',
        int((time.time() - t0) * 1000)))
    return link


def _resolve_stream(url, quiet=False):
    first = kodi.setting('playback.resolvers_first', 'true') != 'false'
    if first:
        link = resolvers.resolve(url)  # الحزمة أولاً
        if link:
            return link
    try:
        import resolveurl
        resolved = resolveurl.resolve(url)
        if resolved:
            kodi.log('ResolveURL handled %s' % url.split('/')[2])
            return resolved
    except ImportError:
        kodi.log_error('script.module.resolveurl is not installed')
    except Exception as e:
        kodi.log_error('ResolveURL failed on %s: %s' % (url, e))
    if not first:
        link = resolvers.resolve(url)
        if link:
            return link
    # رابط مباشر (mp4/m3u8) يشتغل من غير حل
    if url.lower().split('?')[0].endswith(('.mp4', '.m3u8', '.mkv', '.webm')) and not hosters.is_blocked(url):  # الـlockers بتنتهي بـ.mp4 بس هي صفحة HTML
        return url
    # آخر احتياطي: محلل V3 العام (fallback.py) لما مفيش محلل للهوستر أو كلهم فشلوا
    link = fallback.resolve(url)
    if not link and not quiet:  # مفيش محلل للهوستر ده: نسجّله عشان نعرف إيه الناقص
        kodi.log('UNRESOLVED hoster host=%s url=%s' % (urlsplit(url.split('$$')[0]).netloc, _safe(url.split('$$')[0])))
    return link
