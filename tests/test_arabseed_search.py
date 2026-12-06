# -*- coding: utf-8 -*-
"""Tests for the Arabseed search filter: a search for a name with a year-like number
(Blade Runner 2099) must keep the card, and episode matching must still work.

Run from the repo root:  python3 -m unittest discover -s tests -v
No Kodi needed: the Kodi modules are replaced by small fakes before the addon is imported.
"""
import importlib
import os
import sys
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, 'plugin.video.matrixv3')
sys.path.insert(0, ADDON)

CARD_NAME = 'مسلسل Blade Runner 2099 الموسم الاول الحلقة 8 الثامنة والاخيرة مترجمة'
CARD_URL = 'https://m.myseed.tv/series/blade-runner-2099-s1-eps/'
CARD_HTML = (
    '<div class="item__contents"><a href="%s"><img data-src="https://img.example/p.jpg" alt="%s">'
    '</a></li>' % (CARD_URL, CARD_NAME)
)


def _install_fake_kodi():
    xbmc = types.ModuleType('xbmc')
    xbmc.LOGINFO = 1
    xbmc.LOGERROR = 4
    xbmc.log = lambda msg, level=0: None
    xbmc.getCondVisibility = lambda cond: False
    addon = types.ModuleType('xbmcaddon')

    class FakeAddon(object):
        def __init__(self, *a, **k):
            pass

        def getAddonInfo(self, key):
            return {'id': 'plugin.video.matrixv3', 'path': ADDON, 'profile': ADDON}.get(key, '')

        def getSetting(self, key):
            return ''
    addon.Addon = FakeAddon
    sys.modules['xbmc'] = xbmc
    sys.modules['xbmcaddon'] = addon
    for name in ('xbmcgui', 'xbmcplugin', 'xbmcvfs'):
        sys.modules[name] = types.ModuleType(name)


def _fresh_arabseed():
    """Import the addon's modules again so every test starts from the fakes above."""
    for mod in [m for m in sys.modules if m == 'resources' or m.startswith('resources.')]:
        del sys.modules[mod]
    _install_fake_kodi()
    saved = sys.argv
    sys.argv = ['plugin://plugin.video.matrixv3/', '1']  # items.py reads the handle from argv at import
    try:
        return importlib.import_module('resources.lib.sites.arabseed')
    finally:
        sys.argv = saved


class FakeParams(object):
    def __init__(self, values):
        self.values = values

    def require(self, key):
        return self.values[key]

    def get(self, key, default=''):
        return self.values.get(key, default)


class CleanTitleTests(unittest.TestCase):
    def setUp(self):
        self.ars = _fresh_arabseed()

    def test_year_is_stripped_without_keep(self):
        title, year = self.ars._clean_title(CARD_NAME)
        self.assertEqual((title, year), ('Blade Runner', '2099'))

    def test_year_is_kept_when_search_name_has_it(self):
        title, year = self.ars._clean_title(CARD_NAME, keep=('Blade Runner 2099',))
        self.assertEqual((title, year), ('Blade Runner 2099', ''))


class ListingSearchTests(unittest.TestCase):
    def setUp(self):
        self.ars = _fresh_arabseed()
        self.rows = []
        self.patches = [
            mock.patch.object(self.ars.http, 'fetch', return_value=CARD_HTML),
            mock.patch.object(self.ars.items, 'directory', side_effect=lambda rows, **k: self.rows.extend(rows)),
            mock.patch.object(self.ars.meta, 'add_tmdb', side_effect=lambda rows: None),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _list(self, search):
        self.rows = []
        self.ars.listing(FakeParams({'sUrl': 'https://m.myseed.tv/search/x', 'search': search}))
        return self.rows

    def test_search_with_year_keeps_the_card(self):
        rows = self._list('Blade Runner 2099')
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0].title, 'Blade Runner 2099')
        self.assertEqual(rows[0].mediatype, 'tvshow')

    def test_search_without_year_keeps_the_card(self):
        self.assertEqual(len(self._list('Blade Runner')), 1)

    def test_search_for_other_year_still_rejects_the_card(self):
        self.assertEqual(self._list('Blade Runner 2049'), [])


class EpisodeMatchTests(unittest.TestCase):
    def setUp(self):
        self.ars = _fresh_arabseed()

    def test_episode_card_matches_tmdb_name_with_year(self):
        cards = [(CARD_URL, 'https://img.example/p.jpg', CARD_NAME)]
        found = self.ars._match_card(cards, ['Blade Runner 2099'], True)
        self.assertIsNotNone(found)
        url, poster, (title, year) = found
        self.assertEqual(url, CARD_URL)
        self.assertEqual((title, year), ('Blade Runner 2099', ''))

    def test_other_year_card_does_not_match(self):
        cards = [(CARD_URL, '', CARD_NAME)]
        self.assertIsNone(self.ars._match_card(cards, ['Blade Runner 2049'], True))


if __name__ == '__main__':
    unittest.main()
