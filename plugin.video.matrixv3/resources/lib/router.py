# -*- coding: utf-8 -*-
"""router.py - الخريطة بين العنوان والدالة.
The router: (site, action) -> one function. Sites register their
functions with the @route decorator when they are imported.
Every error ends as a short notification, never a crash dialog.
"""
import sys
import traceback

from resources.lib import kodi, sitecfg

ROUTES = {}


def route(site, action):
    """سجّل دالة لعنوان معين: @route('arabseed', 'list')"""
    def deco(fn):
        ROUTES[(site, action)] = fn
        return fn
    return deco


def dispatch(p):
    """ينفّذ الدالة المطلوبة. play عام لكل المواقع."""
    site = p.get('site')
    action = p.get('action', 'menu')
    kodi.trace('route: site=%s action=%s keys=%s' % (site, action, sorted(getattr(p, '_d', {}).keys())))
    if action == 'play':
        from resources.lib import playback
        playback.play(p)
        return
    if not sitecfg.enabled(site):  # الموقع موقوف من الإعدادات
        kodi.log('router: site %s is disabled in settings' % site)
        kodi.notify_error(kodi.t(30192))
        from resources.lib import items
        items.end_failed()
        return
    fn = ROUTES.get((site, action))
    if fn is None:
        kodi.log_error('no route for site=%s action=%s' % (site, action))
        kodi.notify_error(kodi.t(30052))  # قسم غير موجود
        return
    try:
        fn(p)
    except Exception:
        kodi.log_error(traceback.format_exc())
        if kodi.debug():  # وضع التشخيص: الخطأ الحقيقي يظهر على الشاشة
            short = traceback.format_exc().strip().splitlines()[-1][:120]
            kodi.notify_error('%s: %s' % (kodi.t(30051), short))
        else:
            kodi.notify_error(kodi.t(30051))  # حصل خطأ
        from resources.lib import items
        items.end_failed()  # من غير ده Kodi يفضل يلف
