# -*- coding: utf-8 -*-
"""logsafe.py - تنقية اللوج: أي سطر بيتكتب في لوج Kodi بيعدّي من هنا.
Every log line passes through redact() before it reaches xbmc.log, so passwords, cookies,
tokens, API keys, csrf values and auth headers never land in the log. No Kodi imports here,
so this file is tested offline.
"""
import re

MASK = '***'

# أسماء بتتخفي قيمها لما تيجي كـ key=value أو "key": "value" أو key: value
_SECRET_KEY = (r'(?:password|passwd|pwd|pass|passcode|secret|client_secret|token|access_token|refresh_token'
               r'|id_token|csrf[_\-]*token|api[_\-]?key|apikey|x-api-key|session(?:id)?|sessid|sid'
               r'|auth|bearer)')

# هيدرز كاملة: Cookie / Set-Cookie / Authorization، القيمة كلها تتخفي لحد نهاية السطر أو الـ &/|
_HEADER_LINE = re.compile(r'(?i)\b(Set-Cookie|Cookie|Authorization|Proxy-Authorization)(\s*[:=]\s*)([^\r\n&|]+)')

# key=value / "key": "value" / key: value
_KEY_VALUE = re.compile(
    r'(?i)(["\']?\b' + _SECRET_KEY + r'\b["\']?\s*[:=]\s*)(["\']?)([^&\s"\'|,;}\]\r\n]+)')

# user:pass@ في الرابط
_USERINFO = re.compile(r'(?i)(\b[a-z][a-z0-9+.\-]*://)[^/\s@"\']+@')

# Bearer <token>
_BEARER = re.compile(r'(?i)\b(bearer)\s+[A-Za-z0-9._\-~+/=]+')


def redact(text):
    """يرجّع النص من غير أي سر. النص العادي (عربي، أرقام، أسماء) بيفضل زي ما هو."""
    if text is None:
        return ''
    s = str(text)
    s = _USERINFO.sub(lambda m: m.group(1) + MASK + '@', s)
    s = _HEADER_LINE.sub(lambda m: m.group(1) + m.group(2) + MASK, s)
    s = _KEY_VALUE.sub(lambda m: m.group(1) + m.group(2) + MASK, s)
    s = _BEARER.sub(lambda m: m.group(1) + ' ' + MASK, s)
    return s


def snippet(text, limit=200):
    """أول جزء قصير من صفحة/رد للوج: مسافات مضغوطة، من غير HTML كتير، ومنقّى من الأسرار."""
    if not text:
        return ''
    if isinstance(text, bytes):
        text = text.decode('utf-8', 'replace')
    s = re.sub(r'<script[\s\S]*?</script>', ' ', str(text), flags=re.I)
    s = re.sub(r'<style[\s\S]*?</style>', ' ', s, flags=re.I)
    s = ' '.join(s.split())
    s = redact(s)
    return s[:limit] + ('...' if len(s) > limit else '')


def short(text, limit=80):
    """سطر قصير (عنوان، اسم كارت): مسافات مضغوطة و منقّى."""
    s = redact(' '.join(str(text or '').split()))
    return s[:limit] + ('...' if len(s) > limit else '')


def host_of(url):
    """الهوست بس من الرابط (من غير path ولا query)."""
    m = re.match(r'^[a-zA-Z][a-zA-Z0-9+.\-]*://([^/?#|\s]+)', str(url or ''))
    if m:
        return m.group(1).split('@')[-1]
    m = re.match(r'^([^/?#|\s]+)', str(url or ''))
    return m.group(1) if m else ''
