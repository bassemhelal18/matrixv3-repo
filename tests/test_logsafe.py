# -*- coding: utf-8 -*-
"""Tests for the log helper: secrets never reach the Kodi log, normal text stays readable.

Run from the repo root:  python3 -m unittest discover -s tests -v
No Kodi needed: the Kodi modules are replaced by small fakes before kodi.py is imported.
"""
import os
import re
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, 'plugin.video.matrixv3')
sys.path.insert(0, ADDON)

from resources.lib import logsafe  # noqa: E402


class RedactTests(unittest.TestCase):
    def test_password_and_token_values_are_hidden(self):
        out = logsafe.redact('login password=hunter2&user=bassem api_key: AKIA123 token="abc.def"')
        self.assertNotIn('hunter2', out)
        self.assertNotIn('AKIA123', out)
        self.assertNotIn('abc.def', out)
        self.assertIn('user=bassem', out)  # non-secret key stays

    def test_cookie_and_authorization_headers_are_hidden(self):
        out = logsafe.redact('Cookie: cf_clearance=SECRETVALUE; sid=XYZ | Authorization: Bearer ZZZTOKEN')
        self.assertNotIn('SECRETVALUE', out)
        self.assertNotIn('XYZ', out)
        self.assertNotIn('ZZZTOKEN', out)

    def test_kodi_style_header_suffix_is_hidden(self):
        out = logsafe.redact('https://cdn.example.com/v.m3u8|Cookie=sess=TOPSECRET&User-Agent=Mozilla')
        self.assertNotIn('TOPSECRET', out)
        self.assertIn('User-Agent=Mozilla', out)

    def test_userinfo_in_url_is_hidden(self):
        out = logsafe.redact('https://bassem:P4ssw0rd@host.example/page')
        self.assertNotIn('P4ssw0rd', out)
        self.assertIn('host.example/page', out)

    def test_csrf_in_page_snippet_is_hidden(self):
        page = "<script>var x = {'csrf__token': 'TOKEN123', 'psot_id': '55'};</script><p>مرحبا</p>"
        out = logsafe.snippet(page, 300)
        self.assertNotIn('TOKEN123', out)
        self.assertNotIn('<script', out)
        self.assertIn('مرحبا', out)

    def test_arabic_and_search_terms_stay_readable(self):
        self.assertEqual(logsafe.redact('بحث: Blade Runner 2099 / بليد رانر'), 'بحث: Blade Runner 2099 / بليد رانر')
        self.assertEqual(logsafe.redact('episode 2 of 10'), 'episode 2 of 10')

    def test_snippet_is_short_and_collapsed(self):
        out = logsafe.snippet('a\n\n   b ' * 200, 50)
        self.assertLessEqual(len(out), 53)
        self.assertNotIn('\n', out)

    def test_host_of_drops_path_and_query(self):
        self.assertEqual(logsafe.host_of('https://ex.site/a/b?token=1|Referer=x'), 'ex.site')
        self.assertEqual(logsafe.host_of('ex.site/x'), 'ex.site')


class KodiLogTests(unittest.TestCase):
    """kodi.log must pass every line through redact(), and trace must respect diag.trace."""

    def setUp(self):
        self.written = []
        self.settings = {}
        xbmc = types.ModuleType('xbmc')
        xbmc.LOGINFO = 1
        xbmc.LOGERROR = 4
        xbmc.log = lambda msg, level=0: self.written.append((level, msg))
        addon = types.ModuleType('xbmcaddon')

        class FakeAddon(object):
            def __init__(self, *a, **k):
                pass

            def getAddonInfo(self, key):
                return {'id': 'plugin.video.matrixv3', 'path': ADDON, 'profile': ADDON}.get(key, '')

            def getSetting(self, key):
                return self.settings_ref.get(key, '')
        FakeAddon.settings_ref = self.settings
        addon.Addon = FakeAddon
        for name in ('xbmcgui', 'xbmcplugin', 'xbmcvfs'):
            sys.modules[name] = types.ModuleType(name)
        sys.modules['xbmc'] = xbmc
        sys.modules['xbmcaddon'] = addon
        for mod in [m for m in sys.modules if m.startswith('resources.lib.kodi')]:
            del sys.modules[mod]
        # "from resources.lib import kodi" returns the package attribute if it is still set,
        # so drop it too, or every test would reuse the first test's fake xbmc.
        lib_pkg = sys.modules.get('resources.lib')
        if lib_pkg is not None and hasattr(lib_pkg, 'kodi'):
            delattr(lib_pkg, 'kodi')
        from resources.lib import kodi
        self.kodi = kodi

    def test_log_hides_secret(self):
        self.kodi.log('play: https://x.example/a.mp4?token=SHH123 cookie=abc123')
        text = ' '.join(m for _, m in self.written)
        self.assertNotIn('SHH123', text)
        self.assertNotIn('abc123', text)
        self.assertIn('[MatrixV3]', text)

    def test_trace_is_on_by_default_and_off_by_setting(self):
        self.kodi.trace('arabseed search term=%r' % 'Blade Runner 2099')
        self.assertTrue(any('TRACE' in m and 'Blade Runner 2099' in m for _, m in self.written))
        self.settings['diag.trace'] = 'false'
        before = len(self.written)
        self.kodi.trace('should not appear')
        self.assertEqual(len(self.written), before)


class SettingsTests(unittest.TestCase):
    def test_trace_setting_exists_and_defaults_on(self):
        with open(os.path.join(ADDON, 'resources', 'settings.xml'), encoding='utf-8') as f:
            xml = f.read()
        m = re.search(r'<setting id="diag\.trace".*?<default>(\w+)</default>', xml, re.S)
        self.assertIsNotNone(m)
        self.assertEqual(m.group(1), 'true')


if __name__ == '__main__':
    unittest.main()
