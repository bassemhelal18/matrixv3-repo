# -*- coding: utf-8 -*-
"""kodi.py - كل تعاملنا مع Kodi نفسه في هذا الملف فقط.
Every call into Kodi lives in this one file. The rest of the code talks
to these small functions, so the addon is easy to read and easy to test
offline (tests replace this module with a fake).
"""
import xbmc
import xbmcaddon
import xbmcgui
import xbmcplugin
import xbmcvfs

from resources.lib import logsafe

ADDON = xbmcaddon.Addon()
ADDON_ID = ADDON.getAddonInfo('id')


def log(msg):
    xbmc.log('[MatrixV3] %s' % logsafe.redact(msg), xbmc.LOGINFO)


def log_debug(msg):
    """سطر لوج إضافي في وضع التشخيص بس."""
    if debug():
        xbmc.log('[MatrixV3] DEBUG: %s' % logsafe.redact(msg), xbmc.LOGINFO)


def log_error(msg):
    xbmc.log('[MatrixV3] ERROR: %s' % logsafe.redact(msg), xbmc.LOGERROR)


def trace_on():
    """سطور التتبع التفصيلي (diag.trace). مفتوحة افتراضياً في البيلد ده."""
    return setting('diag.trace', 'true') != 'false'


def trace(msg):
    """سطر تتبع: بحث، كروت، سيرفرات، فحص، تشغيل، Up Next، وقت. بيتقفل من الإعداد."""
    if trace_on():
        xbmc.log('[MatrixV3] TRACE: %s' % logsafe.redact(msg), xbmc.LOGINFO)


def t(string_id):
    """ترجمة نص من ملفات اللغة. Translate a string id."""
    return ADDON.getLocalizedString(string_id)


def setting(key, default=''):
    v = ADDON.getSetting(key)
    return v if v != '' else default


def set_setting(key, value):
    ADDON.setSetting(key, value)


def notify(title, msg, ms=4000):
    xbmcgui.Dialog().notification(title, msg, xbmcgui.NOTIFICATION_INFO, ms)


def debug():
    """وضع التشخيص شغال؟ (أخطاء تظهر على الشاشة بتفاصيلها)."""
    return setting('diag.debug', 'false') == 'true'


def notify_error(msg):
    xbmcgui.Dialog().notification('MatrixV3', msg, xbmcgui.NOTIFICATION_ERROR, 5000)


def keyboard(heading=''):
    kb = xbmc.Keyboard('', heading)
    kb.doModal()
    return kb.getText() if kb.isConfirmed() else ''


def addon_path():
    return ADDON.getAddonInfo('path')


def profile_path():
    """مجلد بيانات الإضافة (cache، إعدادات التحديث)."""
    p = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
    if not xbmcvfs.exists(p):
        xbmcvfs.mkdirs(p)
    return p


def addons_dir():
    """مجلد كل الإضافات - يستخدمه موديول التحديث."""
    return xbmcvfs.translatePath('special://home/addons/')


def open_settings():
    ADDON.openSettings()
