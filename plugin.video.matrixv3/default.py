# -*- coding: utf-8 -*-
"""default.py - نقطة الدخول الوحيدة للإضافة.
The only entry point. Reads the plugin URL, hands it to the router.
No logic lives here on purpose.
"""
import sys

from resources.lib import kodi, params, router
from resources.lib import sites  # noqa: F401  (imports register every site's routes)
from resources.lib import update


def main_menu(p):
    """القائمة الرئيسية: المواقع الشغالة بس (من الإعدادات) + بحث + الإعدادات."""
    from resources.lib import icons, items, sitecfg
    base = sys.argv[0]
    rows = [items.Item(kodi.t(30142), params.build_url(base, action='continue'),
                       icon=icons.for_string(30142))]
    rows.append(items.Item(kodi.t(30240), params.build_url(base, action='favorites'),
                           icon=icons.for_string(30240)))  # قائمتي
    live = sitecfg.enabled_sites()
    for s in live:  # الموقع الموقوف مابيظهرش
        rows.append(items.Item(kodi.t(s['label']), params.build_url(base, site=s['id'], action='menu'),
                               icon=icons.for_string(s['label'])))
    if live:  # بحث واحد في كل المواقع الشغالة (globalsearch)
        rows.append(items.Item(kodi.t(30002), params.build_url(base, action='gsearch'),
                               icon=icons.for_string(30002)))
    rows.append(items.Item(kodi.t(30040), params.build_url(base, action='settings'),
                           icon=icons.for_string(30040), is_folder=False, playable=False))
    items.directory(rows)
    # تحديث اختياري: لا يعمل إلا لو فعّله المستخدم من الإعدادات.
    update.check_updates(silent=True)


if __name__ == '__main__':
    p = params.Params(sys.argv[2] if len(sys.argv) > 2 else '')
    if p.get('action') == 'settings':
        kodi.open_settings()
    elif p.get('action') == 'install_player':  # من زرار الإعدادات (RunPlugin، من غير site)
        from resources.lib import tmdbhelper
        tmdbhelper.run()
    elif p.get('action') == 'gsearch':  # بحث في كل المواقع (من غير site)
        from resources.lib import globalsearch
        globalsearch.show(p)
    elif p.get('action') == 'continue':  # كمّل مشاهدة (من غير site)
        from resources.lib import resume
        resume.show(p)
    elif p.get('action') == 'continue_remove':  # شيل من كمّل مشاهدة (RunPlugin من قايمة الضغط)
        from resources.lib import resume
        resume.remove(p)
    elif p.get('action') == 'favorites':  # قائمتي (من غير site)
        from resources.lib import favorites
        favorites.show(p)
    elif p.get('action') == 'fav_add':  # ضيف لقائمتي (RunPlugin من قايمة الضغط)
        from resources.lib import favorites
        favorites.add(p)
    elif p.get('action') == 'fav_remove':  # شيل من قائمتي (RunPlugin من قايمة الضغط)
        from resources.lib import favorites
        favorites.remove(p)
    elif p.get('action') == 'clear_cache':  # امسح الكاش (من زرار الإعدادات)
        from resources.lib import http
        n = http.clear_cache()
        kodi.notify('MatrixV3', kodi.t(30239) % n)
    elif not p.get('site'):
        main_menu(p)
    else:
        router.dispatch(p)
