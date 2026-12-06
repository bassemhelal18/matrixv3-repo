# -*- coding: utf-8 -*-
"""subtitles.py - ترجمة عربية تلقائية وقت التشغيل (OpenSubtitles، من غير حساب).
Arabic subtitles at play time from the public OpenSubtitles v3+ endpoint
(2-letter language code, no account, no key). One JSON lookup by IMDb id,
one file download, converted to .srt in the profile folder. The whole
thing runs under a tight time budget: slow or missing subtitles never
delay the video. Failures are log lines, never dialogs.
"""
import os

from resources.lib import http, kodi

API = 'https://opensubtitles.stremio.homes/%s/ai-translated=false|from=all|auto-adjustment=false/subtitles/%s/%s.json'
MAX_BYTES = 2 * 1024 * 1024


def enabled():
    return kodi.setting('subs.enabled', 'true') == 'true'


def _lang():
    """كود اللغة (حرفين). الافتراضي ar."""
    v = (kodi.setting('subs.lang', 'ar') or 'ar').strip().lower()[:2]
    return v or 'ar'


def _dir():
    d = os.path.join(kodi.profile_path(), 'subtitles')
    if not os.path.isdir(d):
        os.makedirs(d)
    return d


def _to_srt(text):
    """VTT -> SRT: شيل الهيدر والـ NOTEs، فك entities، النقطة تبقى فاصلة، ترقيم الكيوهات."""
    import html as _html
    import re as _re
    text = _html.unescape(text.replace('\r\n', '\n').replace('\r', '\n'))
    out, n = [], 0
    for block in _re.split(r'\n\s*\n', text):
        lines = [l for l in block.strip().split('\n') if l.strip()]
        if not lines or lines[0].startswith(('WEBVTT', 'NOTE')):
            continue
        if '-->' not in lines[0] and len(lines) > 1:  # سطر رقم/معرف قبل التوقيت
            lines = lines[1:]
        if not lines or '-->' not in lines[0]:
            continue
        stamp = _re.sub(r'(\d\d:\d\d:\d\d)\.(\d\d\d)', r'\1,\2', lines[0])
        stamp = _re.sub(r'\s+[^\s>]*$', '', stamp.split('-->')[0]) + ' --> ' + stamp.split('-->')[1].strip().split(' ')[0]
        n += 1
        out.append('\n'.join([str(n), stamp] + lines[1:]))
    return '\n\n'.join(out) + '\n' if out else ''


def fetch(imdb_id, media_type, season='', episode=''):
    """يرجع مسار ملف srt محلي أو '' (مفيش/فشل/مقفول). media_type: movie أو series."""
    if not enabled() or not imdb_id:
        return ''
    if media_type == 'series':
        vid = '%s:%s:%s' % (imdb_id, season or '1', episode or '1')
    else:
        vid = imdb_id
    lang = _lang()
    try:
        import json
        url = API % (lang, 'series' if media_type == 'series' else 'movie', vid)
        raw = http.fetch(url, cache_minutes=1440, timeout=4)  # قايمة نادرة التغير: كاش يوم، رد سريع أو تجاهل
        subs = json.loads(raw).get('subtitles') or []
        if not subs:
            kodi.log('subs: none for %s lang=%s' % (vid, lang))
            return ''
        link = subs[0].get('url', '')
        body = http.fetch(link, cache_minutes=10080, timeout=6)  # الملف ثابت: كاش أسبوع
        if len(body) > MAX_BYTES:
            kodi.log_error('subs: file too big for %s' % vid)
            return ''
        srt = _to_srt(body)
        if not srt:
            kodi.log_error('subs: empty after convert for %s' % vid)
            return ''
        path = os.path.join(_dir(), '%s-%s.srt' % (lang, subs[0].get('sub_id', 'x')))
        with open(path, 'w', encoding='utf-8') as f:
            f.write(srt)
        kodi.log('subs: ok %s lang=%s -> %s' % (vid, lang, path))
        return path
    except Exception as e:  # بطء أو غياب الترجمة مايعطّلش التشغيل أبداً
        kodi.log_error('subs: %s (%s)' % (vid, str(e)[:80]))
        return ''
