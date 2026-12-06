# -*- coding: utf-8 -*-
"""pubdns.py - DNS مخصص: حل أسماء النطاقات من سيرفر DNS عام بدل DNS الشركة (لو الشركة بتحجب).
مفيش تجاوز لأي حماية: بس بنسأل سيرفر DNS تاني عن عنوان النطاق،
والاتصال نفسه (TLS/SNI/Host) بيفضل باسم النطاق الأصلي زي ما هو.
الاختيار من الإعدادات: dns.server = system | 1.1.1.1 | 8.8.8.8 | custom (+ dns.custom)."""
import random
import socket
import struct
import time

from resources.lib import kodi

_ORIG = socket.getaddrinfo  # نداء النظام الأصلي (احتياطي دائماً)
_CACHE = {}  # host -> (ip, وقت الانتهاء)
TTL = 3600  # كاش ساعة: الـ IP نادراً بيتغير
_TIMEOUT = 2.0  # الرد غالق/متجاهل -> النظام من غير ما نعطّل


def server():
    """سيرفر الـ DNS المطلوب (IPv4)، أو '' لو النظام. القيمة الغلط = النظام."""
    s = kodi.setting('dns.server', 'system').strip()
    if s == 'custom':
        s = kodi.setting('dns.custom', '').strip()
    if s in ('', 'system'):
        return ''
    try:
        socket.inet_aton(s)
        parts = s.split('.')
        return s if len(parts) == 4 and all(p.isdigit() and int(p) < 256 for p in parts) else ''
    except (OSError, TypeError, ValueError):
        return ''


def _query(host, srv):
    """سؤال A record لسيرفر DNS ببروتوكول UDP الخام. IP أو '' عند أي فشل."""
    tid = random.randint(0, 0xFFFF)
    q = struct.pack('>HHHHHH', tid, 0x0100, 1, 0, 0, 0)
    for part in host.split('.'):
        q += bytes([len(part)]) + part.encode('ascii', 'ignore')
    q += struct.pack('>BHH', 0, 1, 1)  # نهاية الاسم + نوع A + class IN
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(_TIMEOUT)
        s.sendto(q, (srv, 53))
        data, _ = s.recvfrom(512)
        s.close()
    except OSError:
        return ''
    return _parse(data, tid)


def _parse(data, tid):
    """أول A record من الرد (يدعم ضغط الأسماء 0xC0). '' لو الرد مش لينا أو مفيهوش A."""
    if len(data) < 12:
        return ''
    rtid, _flags, qd, an = struct.unpack('>HHHH', data[:8])
    if rtid != tid or not an:
        return ''
    pos = 12
    for _ in range(qd):  # سكّي سكشن الأسئلة
        pos = _skip_name(data, pos) + 4
    for _ in range(an):
        pos = _skip_name(data, pos)
        if pos + 10 > len(data):
            return ''
        rtype, _rclass, _ttl, rdlen = struct.unpack('>HHIH', data[pos:pos + 10])
        pos += 10
        if rtype == 1 and rdlen == 4 and pos + 4 <= len(data):
            return socket.inet_ntoa(data[pos:pos + 4])
        pos += rdlen
    return ''


def _skip_name(data, pos):
    """يتخطى اسم (عادي أو مضغوط) في الرد ويرجع مكان اللي بعده."""
    while pos < len(data):
        n = data[pos]
        if n & 0xC0 == 0xC0:
            return pos + 2  # مؤشر ضغط: بايتين وبس
        if n == 0:
            return pos + 1
        pos += 1 + n
    return pos


def resolve(host):
    """IP للنطاق من سيرفر الـ DNS المخصص (كاش ساعة)، أو '' لو الاختيار النظام أو فشل."""
    srv = server()
    if not srv:
        return ''
    hit = _CACHE.get(host)
    if hit and hit[1] > time.time():
        return hit[0]
    ip = _query(host, srv)
    if ip:
        _CACHE[host] = (ip, time.time() + TTL)
        kodi.log('pubdns: %s -> %s (via %s)' % (host, ip, srv))
    else:
        kodi.log_error('pubdns: no answer for %s from %s, using system DNS' % (host, srv))
    return ip


def _is_ip(host):
    try:
        parts = host.split('.')
        return len(parts) == 4 and all(p.isdigit() and int(p) < 256 for p in parts)
    except (AttributeError, ValueError):
        return False


def _patched(host, port, *a, **k):
    """بديل getaddrinfo: دومينات http/https بس من الـ DNS المخصص، والباقي من النظام.
    أي خطأ أو غياب إجابة يرجّع نداء النظام الأصلي: مفيش حجب جديد بيتعمل."""
    try:
        if host and port in (80, 443, '80', '443', 'http', 'https') and not _is_ip(host):
            ip = resolve(host)
            if ip:
                return _ORIG(ip, port, *a, **k)
    except Exception as e:
        kodi.log_error('pubdns: %s' % e)
    return _ORIG(host, port, *a, **k)


def install():
    """التركيب مرة واحدة. الالتفاف بيقرأ الإعداد عند كل نداء، فتغيير الإعداد أثره فوري."""
    if getattr(socket.getaddrinfo, '_pubdns', False):
        return
    _patched._pubdns = True
    socket.getaddrinfo = _patched
