# -*- coding: utf-8 -*-
"""upnext.py - إشارة Up Next (إضافة service.upnext لازم تكون متثبتة).
Sends the 'upnext_data' signal after an episode starts: current episode,
next episode, and a plugin URL that plays the next episode on its own (mode=auto).
Protocol: JSONRPC.NotifyAll, sender '<addon id>.SIGNAL', message 'upnext_data',
data = [base64(json)]  (service.upnext resources/lib/utils.py event()).
"""
import base64
import json
import sys

from resources.lib import kodi, params, tmdb

ADDON_ID = 'plugin.video.matrixv3'
# كل موقع بيسجّل دالة: (اسم، الموسم الحالي، رابط صفحة المسلسل) -> (موسم، رقم، رابط، [(رقم، رابط)]) أو None
NEXT_SEASON = {}


def signal_mode():
    m = kodi.setting('upnext.signal', 'normal')
    return m if m in ('normal', 'delay', 'off') else 'normal'


DELAY_SECONDS = 6


def enabled():
    if signal_mode() == 'off':
        return False
    if kodi.setting('upnext.enabled', 'true') == 'false':
        return False
    try:
        import xbmc
        return bool(xbmc.getCondVisibility('System.HasAddon(service.upnext)'))
    except Exception:
        return False


def _cache_file():
    import os
    return os.path.join(kodi.profile_path(), 'episodes.json')


def remember(site, name, season, pairs):
    """يحفظ قايمة حلقات الموسم [(رقم، رابط)] عشان نعرف الحلقة اللي بعدها وقت التشغيل."""
    try:
        try:
            with open(_cache_file(), encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        data['%s|%s|%s' % (site, name, season)] = [[n, u] for n, u in pairs]
        if len(data) > 80:  # كاش صغير: احتفظ بآخر 80 مدخل
            data = dict(list(data.items())[-80:])
        with open(_cache_file(), 'w', encoding='utf-8') as f:
            json.dump(data, f)
    except Exception as e:
        kodi.log_error('upnext remember: %s' % e)


def remember_tmdb(site, name, tmdb_id):
    """يحفظ TMDb id للمسلسل (من قايمة الحلقات) عشان التشغيل يعرفه حتى لو البحث بالاسم فشل."""
    if not tmdb_id:
        return
    try:
        try:
            with open(_cache_file(), encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        data['tmdb|%s|%s' % (site, name)] = str(tmdb_id)
        with open(_cache_file(), 'w', encoding='utf-8') as f:
            json.dump(data, f)
    except Exception as e:
        kodi.log_error('upnext remember_tmdb: %s' % e)


def cached_tmdb(site, name):
    try:
        with open(_cache_file(), encoding='utf-8') as f:
            return str(json.load(f).get('tmdb|%s|%s' % (site, name)) or '')
    except (OSError, ValueError):
        return ''


def remember_show(site, name, show_url):
    """رابط صفحة المسلسل (فيها كل المواسم) عشان نلاقي أول حلقة في الموسم اللي بعده."""
    if not show_url:
        return
    try:
        try:
            with open(_cache_file(), encoding='utf-8') as f:
                data = json.load(f)
        except (OSError, ValueError):
            data = {}
        data['show|%s|%s' % (site, name)] = show_url
        with open(_cache_file(), 'w', encoding='utf-8') as f:
            json.dump(data, f)
    except Exception as e:
        kodi.log_error('upnext remember_show: %s' % e)


def _next_in_next_season(site, name, season):
    """آخر حلقة في الموسم: أول حلقة في الموسم التالي من الموقع، أو None."""
    hook = NEXT_SEASON.get(site)
    try:
        with open(_cache_file(), encoding='utf-8') as f:
            show_url = json.load(f).get('show|%s|%s' % (site, name))
    except (OSError, ValueError):
        show_url = ''
    if not hook or not show_url:
        return None
    try:
        got = hook(name, season, show_url)
    except Exception as e:
        kodi.log_error('upnext next season: %s' % e)
        return None
    if got:
        remember(site, name, got[0], got[3])  # الموسم الجديد يتحفظ، فالحلقات اللي بعدها تشتغل
    return got


def next_episode(site, name, season, episode):
    """(رقم، رابط) الحلقة اللي بعد الحالية في نفس الموسم، أو None."""
    try:
        with open(_cache_file(), encoding='utf-8') as f:
            pairs = json.load(f).get('%s|%s|%s' % (site, name, season)) or []
    except (OSError, ValueError):
        return None
    nums = [(_num(n), n, u) for n, u in pairs]
    later = sorted(x for x in nums if x[0] > _num(episode))
    return (later[0][1], later[0][2]) if later else None


def build(p, m):
    """بيانات الإشارة، أو None لو مش حلقة أو مفيش حلقة بعدها."""
    if p.get('mt') != 'episode':
        return None
    season = str(m.get('season', '') or p.get('season', '1'))
    site = p.get('site', 'arabseed')
    found = next_episode(site, p.get('sName', ''), p.get('season', season), p.get('episode'))
    nseason = season
    if not found:  # آخر حلقة في الموسم؟ جرب الموسم اللي بعده
        got = _next_in_next_season(site, p.get('sName', ''), p.get('season', season))
        if not got:
            return None
        nseason, found = str(got[0]), (got[1], got[2])
    nep, nurl = str(found[0]).strip(), found[1]
    if not nep.isdigit():
        return None
    show = m.get('tvshowtitle') or p.get('sName', '')
    tid = str(m.get('tmdb_id') or cached_tmdb(p.get('site', 'arabseed'), p.get('sName', '')) or '')
    if tid:
        m = dict(m, tmdb_id=tid)
    art = {}
    if m.get('poster'):
        art['tvshow.poster'] = m['poster']
    if m.get('fanart'):
        art['tvshow.fanart'] = m['fanart']
    if m.get('clearlogo'):
        art['tvshow.clearlogo'] = m['clearlogo']
    cur = {'title': m.get('title', ''), 'season': _num(season), 'episode': _num(p.get('episode')),
           'showtitle': show, 'plot': m.get('plot', ''), 'rating': m.get('rating', 0),
           'firstaired': m.get('aired', ''), 'runtime': m.get('duration', 0),
           'playcount': 0, 'art': dict(art, thumb=m.get('poster', ''))}
    if tid:
        cur['uniqueid'] = {'tmdb': tid}
        cur['tmdbid'] = tid
    # بيانات الحلقة الجاية من TMDb لو متاحة (اختياري)
    ep = {}
    try:
        if m.get('tmdb_id'):
            ep = tmdb.episodes(m['tmdb_id'], nseason).get(int(nep)) or {}
    except Exception:
        ep = {}
    nxt = {'title': ep.get('name') or 'Episode %s' % nep, 'season': _num(nseason), 'episode': int(nep),
           'showtitle': show, 'plot': ep.get('plot', ''), 'rating': ep.get('rating', 0),
           'firstaired': ep.get('aired', ''), 'runtime': ep.get('duration', 0), 'playcount': 0,
           'art': dict(art, thumb=ep.get('thumb') or m.get('poster', ''))}
    if tid:
        nxt['uniqueid'] = {'tmdb': tid}
        nxt['tmdbid'] = tid
    base = sys.argv[0] if sys.argv and sys.argv[0] else 'plugin://%s/' % ADDON_ID
    play_url = params.build_url(base, site=p.get('site', 'arabseed'), action='pick', mode='auto',
                                sUrl=nurl, sName=p.get('sName', ''), sThumbnail=p.get('sThumbnail', ''),
                                year=p.get('year', ''), mt='episode', season=nseason, episode=nep)
    out = {'current_episode': cur, 'next_episode': nxt, 'play_url': play_url}
    if tid:
        out['tmdb_id'] = tid
    return out


def _num(v):
    try:
        return int(str(v).strip())
    except ValueError:
        return 0


def _trakt_ids(tid):
    """Up Next بيقرا ids من property script.trakt.ids على الشاشة الرئيسية. غير مؤكد على جهازك."""
    if not tid:
        return
    try:
        import xbmcgui
        xbmcgui.Window(10000).setProperty('script.trakt.ids', json.dumps({'tmdb': int(tid)}))
    except Exception as e:
        kodi.log_error('upnext trakt ids: %s' % e)


def signal(p, stream=''):
    """بعد ما التشغيل يبدأ ببعت الإشارة. أي فشل هنا مايوقّفش التشغيل.
    كل خروج بدري بيتسجّل بسببه (لو الـpopup ماظهرش، اللوج بيقول ليه)."""
    try:
        if not enabled():
            kodi.log('upnext: skipped (signal %s, or service.upnext missing)' % signal_mode())
            return
        if p.get('mt') != 'episode':
            kodi.log('upnext: skipped (not an episode, mt=%s)' % p.get('mt'))
            return
        from resources.lib import meta
        data = build(p, meta.for_play(p))
        if not data:
            kodi.log('upnext: skipped (no next episode: %s)' % _why_none(p))
            return
        import xbmc
        _trakt_ids(data.get('tmdb_id'))
        monitor = xbmc.Monitor()
        player = xbmc.Player()
        waited = 0
        base = (stream or '').split('|')[0]
        matched = not base
        for _ in range(40):  # استنى لحد ما الفيديو *ده* يبدأ (40 ثانية بحد أقصى)
            if player.isPlayingVideo():
                # لو الحلقة اللي قبلها لسه شغالة (الحلقة التالية من Up Next)، ماتبعتش الإشارة لها
                matched = not base or _same_file(player, base)
                if matched:
                    break
            if monitor.waitForAbort(1):
                break
            waited += 1
        if signal_mode() == 'delay' and not monitor.waitForAbort(DELAY_SECONDS):
            waited += DELAY_SECONDS  # نسيب إشارة TMDb Helper توصل الأول
        kodi.trace('upnext: wait done waited=%ss matched=%s playing=%s' % (waited, matched, player.isPlayingVideo()))
        if not matched:
            kodi.log_error('upnext: new stream never showed as playing file after %ss, sending anyway' % waited)
        if not player.isPlayingVideo():
            kodi.log_error('upnext: skipped (player not playing after %ss)' % waited)
            return
        encoded = base64.b64encode(json.dumps(data).encode('utf-8')).decode('ascii')
        kodi.trace('upnext: data sent to Kodi %s' % json.dumps(data, ensure_ascii=False)[:800])
        xbmc.executeJSONRPC(json.dumps({
            'jsonrpc': '2.0', 'id': 1, 'method': 'JSONRPC.NotifyAll',
            'params': {'sender': '%s.SIGNAL' % ADDON_ID, 'message': 'upnext_data', 'data': [encoded]}}))
        kodi.log('upnext: signal sent after %ss wait, S%sE%s, tmdb %s, next episode %s' % (
            waited, p.get('season'), p.get('episode'), data.get('tmdb_id') or 'none', data['next_episode']['episode']))
    except Exception as e:
        kodi.log_error('upnext: %s' % e)


def _same_file(player, base):
    try:
        return player.getPlayingFile().split('|')[0] == base
    except Exception:
        return True  # مانعرفش نقارن: ماتعطّلش الإشارة


def _why_none(p):
    """سبب غياب الحلقة الجاية، للوج بس."""
    key = (p.get('site', 'arabseed'), p.get('sName', ''), p.get('season', '1'))
    try:
        with open(_cache_file(), encoding='utf-8') as f:
            pairs = json.load(f).get('%s|%s|%s' % key)
    except (OSError, ValueError):
        return 'no cache file'
    if pairs is None:
        return 'season not in cache, key=%s' % '|'.join(key)
    nums = [str(n) for n, _ in pairs]
    return 'episode %s is the last of %d cached (%s)' % (p.get('episode'), len(nums), ','.join(nums[-3:]))
