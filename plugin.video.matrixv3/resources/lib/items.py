# -*- coding: utf-8 -*-
"""items.py - بناء صفوف Kodi في مكان واحد.
One place builds Kodi rows. A site returns Item objects; directory()
draws them. Nothing else in the addon touches xbmcgui/xbmcplugin.
"""
import sys

import xbmcgui
import xbmcplugin

from resources.lib import kodi, resolvers, titles

HANDLE = int(sys.argv[1]) if len(sys.argv) > 1 else -1


class Item(object):
    """صف واحد في قائمة: فيلم، مسلسل، موسم، حلقة أو سيرفر."""

    def __init__(self, title, url='', poster='', fanart='', plot='', year='',
                 mediatype='', season='', episode='', is_folder=True,
                 clearlogo='', tmdb_id='', tvshowtitle='', extra=None, thumb='', icon='', playable=True, resume=None, menu=None):
        self.title = titles.clean(title) if mediatype in ('movie', 'tvshow') else title  # بدون مشاهدة/مترجم...
        self.url = url
        self.poster = poster
        self.fanart = fanart
        self.plot = plot
        self.year = year
        self.mediatype = mediatype
        self.season = season
        self.episode = episode
        self.is_folder = is_folder
        self.clearlogo = clearlogo
        self.tmdb_id = tmdb_id
        self.tvshowtitle = tvshowtitle
        self.extra = extra or {}  # aired / rating / duration / title (اسم TMDb)
        self.thumb = thumb  # صورة الحلقة
        self.playable = playable  # False: صف بينفذ أمر (زي الإعدادات)
        self.icon = icon  # أيقونة قائمة (كحلي/أصفر)
        self.resume = resume  # (ثواني، إجمالي) لشريط التقدم
        self.suffix = ''  # نص بيتضاف على الاسم المعروض بس (زي [اسم الموقع] في البحث العام)، والميتاداتا بتفضل نضيفة
        self.menu = menu or []  # [(نص، RunPlugin url)] قايمة الضغط المطوّل


# مفتاح الميتاداتا -> دالة InfoTagVideo (Kodi 20+)
_SETTERS = {
    'title': 'setTitle', 'plot': 'setPlot', 'year': 'setYear',
    'mediatype': 'setMediaType', 'tvshowtitle': 'setTvShowTitle',
    'season': 'setSeason', 'episode': 'setEpisode', 'premiered': 'setPremiered',
    'aired': 'setFirstAired', 'rating': 'setRating', 'duration': 'setDuration',
    'genre': 'setGenres', 'studio': 'setStudios', 'cast': 'setCast',
    'imdbnumber': 'setIMDBNumber', 'originaltitle': 'setOriginalTitle', 'playcount': 'setPlaycount',
}


def set_info(li, info):
    """يحط الميتاداتا بـ InfoTagVideo. setInfo القديمة بس لو الـ Kodi قديم."""
    try:
        tag = li.getVideoInfoTag()
    except AttributeError:
        li.setInfo('video', info)  # Kodi 19
        return
    for key, value in info.items():
        try:
            if key == 'votes':
                continue  # بتتحط مع التقييم
            if key == 'rating':
                tag.setRating(float(value), int(info.get('votes') or 0))
                continue
            if key == 'uniqueids':
                tag.setUniqueIDs(value, 'tmdb')
                continue
            if key == 'cast':
                import xbmc
                value = [xbmc.Actor(c['name'], c.get('role', ''), c.get('order', 0), c.get('thumb', ''))
                         for c in value]
            getattr(tag, _SETTERS[key])(value)
        except Exception as e:  # قيمة غلط في مفتاح واحد ماتكسرش القايمة كلها
            kodi.log_error('set_info: %s=%r failed: %s' % (key, value, e))


def _int(value):
    """رقم أو None (الموقع ساعات يكتب نص في خانة الرقم)."""
    try:
        return int(str(value).strip())
    except ValueError:
        return None


def _fav_entry(it):
    try:
        from resources.lib import favorites
        fav = favorites.menu_for(it)
        return [(fav[0], 'RunPlugin(%s)' % fav[1])] if fav else []
    except Exception as e:
        kodi.log_error('favorites menu: %s' % e)
        return []


def _pick_entry(it):
    """[(نص، PlayMedia(...&action=pick&mode=dialog))] لصف فيلم/حلقة من موقع بيدعم pick، وإلا []."""
    try:
        if it.mediatype not in ('movie', 'episode') or not it.url.startswith('plugin://'):
            return []
        from urllib.parse import urlsplit, parse_qsl, urlencode
        sp = urlsplit(it.url)
        q = dict(parse_qsl(sp.query, keep_blank_values=True))
        if q.get('action') not in ('hosts', 'pick') or q.get('site') in (None, '', 'cimanow'):
            return []
        q.update(action='pick', mode='dialog')
        url = '%s://%s%s?%s' % (sp.scheme, sp.netloc, sp.path, urlencode(q))
        return [(kodi.t(30254), 'PlayMedia(%s)' % url)]
    except Exception as e:
        kodi.log_error('pick menu: %s' % e)
        return []


def _to_listitem(it):
    li = xbmcgui.ListItem(label=it.title + it.suffix)
    info = {'title': it.title, 'plot': it.plot or it.title}
    if _int(it.year):
        info['year'] = _int(it.year)
    if it.mediatype:
        info['mediatype'] = it.mediatype
    if it.tvshowtitle:
        info['tvshowtitle'] = it.tvshowtitle
    if _int(it.season) is not None:
        info['season'] = _int(it.season)
    if _int(it.episode) is not None:
        info['episode'] = _int(it.episode)
    info.update(it.extra)
    set_info(li, info)
    if it.resume and it.resume[1]:
        try:
            li.getVideoInfoTag().setResumePoint(float(it.resume[0]), float(it.resume[1]))
        except Exception:  # Kodi 19: خصائص قديمة
            li.setProperty('ResumeTime', str(int(it.resume[0])))
            li.setProperty('TotalTime', str(int(it.resume[1])))
    if it.tmdb_id:
        li.setProperty('tmdb_id', it.tmdb_id)  # TMDb Helper يقراها
        li.setProperty('TmdbId', it.tmdb_id)
    art = {}
    if it.icon:  # صف قائمة: كل الأنواع من نفس الأيقونة + fanart + clearlogo
        from resources.lib import icons
        art.update(icon=it.icon, thumb=it.icon, poster=it.icon,
                   fanart=icons.fanart(), clearlogo=icons.clearlogo())
    if it.poster:
        art['thumb'] = art['poster'] = it.poster
    if it.thumb:
        art['thumb'] = it.thumb
    if it.fanart:
        art['fanart'] = it.fanart
    if it.clearlogo:
        art['clearlogo'] = it.clearlogo
    if art:
        li.setArt(art)
    menu = [(label, 'RunPlugin(%s)' % url) for label, url in it.menu] if it.menu else _fav_entry(it)
    menu = _pick_entry(it) + menu  # ضغط مطوّل: اختيار السيرفر من قايمة (أي وضع تشغيل)
    if menu:
        li.addContextMenuItems(menu)
    if not it.is_folder and it.playable:
        li.setProperty('IsPlayable', 'true')
    return li


def _mark_progress(rows):
    """علامة اتشاف + شريط تقدم لصفوف الأفلام مركزياً (المواقع بتعمله للحلقات بنفسها).
    الموقع والاسم بيتقروا من رابط الصف نفسه. صف فيه playcount أو resume جاهز مابيتلمسش."""
    from urllib.parse import parse_qsl, urlsplit
    from resources.lib import resume
    for it in rows:
        try:
            if it.mediatype != 'movie' or not it.url.startswith('plugin://'):
                continue
            q = dict(parse_qsl(urlsplit(it.url).query))
            site, name = q.get('site'), q.get('sName')
            if not site or not name:
                continue
            if 'playcount' in it.extra or it.resume:
                continue
            if resume.is_watched(site, name, mt='movie'):
                it.extra['playcount'] = 1
            else:
                it.resume = resume.progress(site, name, mt='movie')  # None لو مفيش تقدم
        except Exception:
            continue  # صف واحد غلط مابيفسدش القايمة


def directory(rows, content='videos'):
    """يرسم قائمة كاملة ويقفلها."""
    try:
        _mark_progress(rows)
    except Exception as e:
        kodi.log_error('mark_progress: %s' % e)
    xbmcplugin.setContent(HANDLE, content)
    xbmcplugin.addDirectoryItems(
        HANDLE, [(it.url, _to_listitem(it), it.is_folder) for it in rows])
    xbmcplugin.endOfDirectory(HANDLE)


def end_failed():
    """يقفل القايمة بفشل: Kodi يبطل يلف (spinner) بعد خطأ."""
    try:
        xbmcplugin.endOfDirectory(HANDLE, succeeded=False)
    except Exception:
        pass


def fail_resolved():
    """يبلّغ Kodi إن مفيش رابط، بدل خطأ 'not playable' الغامض."""
    xbmcplugin.setResolvedUrl(HANDLE, False, xbmcgui.ListItem())


def _apply_meta(li, meta, title):
    """ميتاداتا الفيديو المشغّل: عنوان حقيقي، قصة، صور، تاريخ، تقييم، مدة، أبطال."""
    meta = meta or {}
    info = {'title': meta.get('title') or title or 'MatrixV3'}
    for key in ('plot', 'mediatype', 'tvshowtitle', 'aired', 'genre', 'studio', 'cast',
                'imdbnumber', 'originaltitle', 'votes', 'uniqueids'):
        if meta.get(key):
            info[key] = meta[key]
    for key in ('year', 'season', 'episode', 'duration'):
        if _int(meta.get(key)):
            info[key] = _int(meta[key])
    if meta.get('rating'):
        info['rating'] = float(meta['rating'])
    if meta.get('imdb_id') and not meta.get('imdbnumber'):
        info['imdbnumber'] = meta['imdb_id']
    if meta.get('tmdb_id') and not info.get('uniqueids'):
        info['uniqueids'] = dict(tmdb=meta['tmdb_id'], **({'imdb': meta['imdb_id']} if meta.get('imdb_id') else {}))
    set_info(li, info)
    art = {}
    if meta.get('poster'):
        art['thumb'] = art['poster'] = meta['poster']
    if meta.get('fanart'):
        art['fanart'] = meta['fanart']
    if meta.get('clearlogo'):
        art['clearlogo'] = meta['clearlogo']
    if art:
        li.setArt(art)
    if meta.get('tmdb_id'):
        li.setProperty('tmdb_id', meta['tmdb_id'])
        li.setProperty('TmdbId', meta['tmdb_id'])


def is_hls(base):
    """رابط HLS؟ .m3u8 في أي مكان، أو master.txt / .urlset (بعض الهوستات بتسمّي الـmanifest كده)."""
    low = base.lower()
    path = low.split('?')[0]
    return '.m3u8' in low or path.endswith('/master.txt') or '.urlset/' in path


def describe(stream_url):
    """سطر لوج آمن: scheme://host/path بس + نوع التشغيل + أسماء الهيدرز (من غير query ولا قيم الهيدرز ولا توكن)."""
    from urllib.parse import urlsplit
    base, _, header = stream_url.partition('|')
    u = urlsplit(base)
    names = sorted({h.split('=', 1)[0] for h in header.split('&') if '=' in h})
    return '%s://%s%s kind=%s headers=%s' % (u.scheme, u.netloc, u.path, 'hls' if is_hls(base) else 'direct', ','.join(names) or '-')


def precheck_log(stream_url, timeout=5):
    """سطر لوج بس (مابيمنعش التشغيل): لينك mp4 مباشر -> status + content-type بنفس الهيدرز، عشان نعرف ليه فشل (صفحة HTML، 403، 404...).
    ssl بيتخطى لو الرابط فيه verifypeer=false (زي Kodi). أي خطأ = سطر 'precheck skipped'."""
    from urllib.parse import parse_qsl, unquote, urlsplit
    base, _, header = stream_url.partition('|')
    if is_hls(base) or not base.startswith('http'):
        return ''
    host = urlsplit(base).netloc
    try:
        import ssl
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen
        hdr = {k: unquote(v) for k, v in parse_qsl(header, keep_blank_values=True)}
        ctx = ssl._create_unverified_context() if hdr.pop('verifypeer', '') == 'false' else None
        hdr['Range'] = 'bytes=0-1023'
        try:
            r = urlopen(Request(base.replace(' ', '%20'), headers=hdr), timeout=timeout, context=ctx)
            status, ctype = r.status, r.headers.get('Content-Type', '')
            r.close()
        except HTTPError as e:
            status, ctype = e.code, e.headers.get('Content-Type', '')
        bad = 'html page' if 'text/html' in ctype.lower() else ('http %s' % status if status not in (200, 206) else '')
        kodi.log('precheck %s host=%s status=%s type=%s' % ('FAILED: ' + bad if bad else 'ok', host, status, ctype.split(';')[0]))
        return bad
    except Exception as e:
        kodi.log('precheck skipped host=%s (%s)' % (host, str(e)[:60]))
        return ''


def resolve_and_play(stream_url, title='', meta=None, start_at=0, subtitles=''):
    """يسلّم رابط التشغيل النهائي لـ Kodi.
    HLS (m3u8) بيروح لـ inputstream.adaptive مع الهيدرز (زي V2)،
    وباقي الروابط الهيدرز بعد | بيفهمها Kodi من المسار نفسه."""
    xbmcplugin.setResolvedUrl(HANDLE, True, make_listitem(stream_url, title, meta, start_at, subtitles))


def make_listitem(stream_url, title='', meta=None, start_at=0, subtitles=''):
    """ListItem جاهز للتشغيل (ميتاداتا، ترجمة، HLS). بيتستخدم مع setResolvedUrl، وكمان لما نبدّل سيرفر وسط التشغيل."""
    import xbmc
    li = xbmcgui.ListItem(label=(meta or {}).get('title') or title or 'MatrixV3', path=stream_url)
    _apply_meta(li, meta, title)
    if subtitles:
        try:
            li.setSubtitles([subtitles])  # ملف srt محلي (subtitles.py)
        except Exception as e:
            kodi.log_error('setSubtitles: %s' % e)
    if start_at:
        li.setProperty('StartOffset', str(int(start_at)))  # ثواني
    base, _, header = stream_url.partition('|')
    kodi.log('play: ' + describe(stream_url))
    if kodi.setting('diag.precheck', 'false') == 'true':  # افتراضي مقفول: ممكن لينك بتوكن مرة واحدة
        precheck_log(stream_url)
    # VidTube: حتى الـHLS بيتشغّل مباشرة (زي mp4) بالهيدرز بعد |، من غير inputstream.adaptive (وضع تجريبي)
    if is_hls(base) and not resolvers.is_vidtube(stream_url):
        try:
            ver = int(xbmc.getInfoLabel('System.BuildVersion').split('.')[0])
        except ValueError:
            ver = 21
        li.setPath(base)
        li.setProperty('inputstream', 'inputstream.adaptive')
        li.setMimeType('application/vnd.apple.mpegurl')
        li.setContentLookup(False)
        if ver < 21:
            li.setProperty('inputstream.adaptive.manifest_type', 'hls')
        if header:
            li.setProperty('inputstream.adaptive.stream_headers', header)
            if ver >= 22:
                li.setProperty('inputstream.adaptive.common_headers', header)
            else:
                li.setProperty('inputstream.adaptive.manifest_headers', header)
                li.setProperty('inputstream.adaptive.stream_params', header)
    return li
