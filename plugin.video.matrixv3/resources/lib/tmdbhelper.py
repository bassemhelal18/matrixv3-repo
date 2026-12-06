# -*- coding: utf-8 -*-
"""tmdbhelper.py - تثبيت ملف player بتاع TMDb Helper (matrixv3.json).
Copies resources/players/matrixv3.json into TMDb Helper's players folder so
its own "Play using" and next-episode path plays through MatrixV3.
"""
import os

from resources.lib import kodi

TARGET = 'special://profile/addon_data/plugin.video.themoviedb.helper/players/'
NAME = 'matrixv3.json'
LAST_ERROR = ['']
HELPER_ID = 'plugin.video.themoviedb.helper'
# إعدادات TMDb Helper الافتراضية: القيمة = '<اسم الملف> <mode>' (من كود TMDb Helper، فرع nexus)
DEFAULTS = (('default_player_movies', 'matrixv3.json play_movie'),
            ('default_player_episodes', 'matrixv3.json play_episode'))


def site_player(site):
    """ملف player لموقع واحد: أفلام ومسلسلات لكل المواقع."""
    from resources.lib import sitecfg
    sid = site['id']
    base = 'plugin://plugin.video.matrixv3/?site=%s&action=tmdbplay' % sid
    data = {'name': 'MatrixV3 %s' % kodi.t(site['label']), 'plugin': 'plugin.video.matrixv3',
            'priority': 190, 'is_resolvable': 'true', 'make_playlist': 'true', 'episode_groups': 'default',
            'assert': {'play_movie': ['tmdb']},
            'play_movie': base + '&type=movie&tmdb_id={tmdb}'}
    data['assert']['play_episode'] = ['tmdb', 'season', 'episode']
    data['play_episode'] = base + '&type=tv&tmdb_id={tmdb}&season={season}&episode={episode}'
    return data


def _write_sites(folder):
    """matrixv3_<site>.json للمواقع الشغالة، ويمسح بتوع المواقع الموقوفة."""
    import glob
    import json
    from resources.lib import sitecfg
    keep = set()
    for s in sitecfg.enabled_sites():
        name = 'matrixv3_%s.json' % s['id']
        keep.add(name)
        with open(os.path.join(folder, name), 'w', encoding='utf-8') as f:
            json.dump(site_player(s), f, ensure_ascii=False, indent=2)
    for old in glob.glob(os.path.join(folder, 'matrixv3_*.json')):
        if os.path.basename(old) not in keep:
            os.remove(old)
    return sorted(keep)


def install():
    """ينسخ الملف. بيرجّع المسار لو نجح، أو '' لو فشل."""
    LAST_ERROR[0] = ''
    try:
        import xbmcvfs
        src = os.path.join(kodi.addon_path(), 'resources', 'players', NAME)
        with open(src, encoding='utf-8') as f:
            text = f.read()
        folder = xbmcvfs.translatePath(TARGET)
        if not xbmcvfs.exists(folder):
            xbmcvfs.mkdirs(folder)
        dest = os.path.join(folder, NAME)
        with open(dest, 'w', encoding='utf-8') as f:
            f.write(text)
        kodi.log('tmdbhelper: player file installed at %s' % dest)
        kodi.log('tmdbhelper: site players: %s' % ', '.join(_write_sites(folder)))
        return dest
    except Exception as e:
        LAST_ERROR[0] = '%s' % e
        kodi.log_error('tmdbhelper install: %s' % e)
        return ''


def set_defaults():
    """يخلّي MatrixV3 الـplayer الافتراضي للأفلام والحلقات في TMDb Helper.
    بيرجّع [(إعداد، القيمة القديمة، الجديدة)] أو None لو TMDb Helper مش متسطب/فشل."""
    try:
        import xbmcaddon
        helper = xbmcaddon.Addon(HELPER_ID)
        out = []
        for key, value in DEFAULTS:
            old = helper.getSetting(key)
            helper.setSetting(key, value)
            out.append((key, old, helper.getSetting(key) or value))
            kodi.log('tmdbhelper: %s was "%s", now "%s"' % (key, old, value))
        return out
    except Exception as e:
        LAST_ERROR[0] = 'TMDb Helper: %s' % e
        kodi.log_error('tmdbhelper set_defaults: %s' % e)
        return None


def run():
    """إجراء من الإعدادات: نافذة واضحة بالنتيجة والمسار (نجاح أو فشل)."""
    import xbmcgui
    kodi.log('tmdbhelper: install_player requested')
    dest = install()
    if not dest:
        xbmcgui.Dialog().ok('MatrixV3', '%s\n%s\n%s' % (
            kodi.t(30134), TARGET + NAME, LAST_ERROR[0] or '-'))
        return
    changed = set_defaults()
    lines = [kodi.t(30133), dest]
    if changed:
        lines.append(kodi.t(30136))
        lines += ['%s: %s -> %s' % (k, old or '(empty)', new) for k, old, new in changed]
    else:
        lines.append(kodi.t(30137) + ' ' + (LAST_ERROR[0] or ''))
    xbmcgui.Dialog().ok('MatrixV3', '\n'.join(lines))
