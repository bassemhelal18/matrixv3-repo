# -*- coding: utf-8 -*-
"""Tests for VidTube playback without the stream engine:
  - the resolver prefers the best-quality mp4 across the download variants, and only if none
    has an mp4 it hands over an HLS link;
  - a VidTube HLS link is set up as a plain path with its headers (no inputstream.adaptive
    properties), while HLS from other hosts keeps the inputstream.adaptive setup;
  - the probe before start still checks the same URL and headers.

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

VIDTUBE_ORIGIN = 'https%3A%2F%2Fdown.vidtube.one%2F'
UA_HEADERS = ('&Referer=' + VIDTUBE_ORIGIN + '&Origin=' + VIDTUBE_ORIGIN + '&verifypeer=false')
HLS_CDN = 'https://serv-stream-cdn50.example/hls2/01/00084/x_,l,n,h,x,.urlset/master.m3u8?t=tok'
MP4_CDN = 'https://cdn.example/h.mp4?t=2'


class _FakeListItem(object):
    def __init__(self, label='', path='', **kw):
        self.label = label
        self.path = path
        self.props = {}
        self.mime = None
        self.content_lookup = None

    def setPath(self, path):
        self.path = path

    def setProperty(self, key, value):
        self.props[key] = value

    def setMimeType(self, mime):
        self.mime = mime

    def setContentLookup(self, flag):
        self.content_lookup = flag

    def setInfo(self, kind, info):
        self.info = info

    def setArt(self, art):
        pass

    def setSubtitles(self, subs):
        pass


def _install_fake_kodi():
    xbmc = types.ModuleType('xbmc')
    xbmc.LOGINFO = 1
    xbmc.LOGERROR = 4
    xbmc.log = lambda msg, level=0: None
    xbmc.getCondVisibility = lambda cond: False
    xbmc.getInfoLabel = lambda label: '21.0.0'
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
    sys.modules['xbmcgui'].ListItem = _FakeListItem


def _fresh(*names):
    """Import the named addon modules again so every test starts from the fakes above."""
    for mod in [m for m in sys.modules if m == 'resources' or m.startswith('resources.')]:
        del sys.modules[mod]
    _install_fake_kodi()
    saved = sys.argv
    sys.argv = ['plugin://plugin.video.matrixv3/', '1']  # items.py reads the handle from argv at import
    try:
        return [importlib.import_module('resources.lib.' + n) for n in names]
    finally:
        sys.argv = saved


VIDTUBE_PAGES = {
    'https://down.vidtube.one/d/abc.html':
        '<a href="/d/abc_l.html">360p</a><a href="/d/abc_h.html">720p</a><a href="/d/abc_x.html">1080p</a>',
    'https://down.vidtube.one/d/abc_x.html': '<a href="%s">stream</a>' % HLS_CDN,
    'https://down.vidtube.one/d/abc_h.html': '<a href="%s">download</a>' % MP4_CDN,
    'https://down.vidtube.one/d/abc_l.html': '<a href="https://cdn.example/l.mp4?t=3">download</a>',
}


class ResolverPreferenceTests(unittest.TestCase):
    def setUp(self):
        (self.res,) = _fresh('resolvers')

    def _resolve(self, pages):
        seen = []

        def fetch(url, referer=''):
            seen.append(url)
            return pages.get(url, '')
        link = self.res.resolve('https://down.vidtube.one/embed-abc.html$$https://topcinema.example/', fetch=fetch)
        return link, seen

    def test_best_quality_mp4_is_preferred_over_hls_on_a_better_variant(self):
        link, _ = self._resolve(VIDTUBE_PAGES)
        self.assertTrue(link.startswith(MP4_CDN + '|'), link)
        self.assertIn('&Origin=' + VIDTUBE_ORIGIN, link)

    def test_variants_are_read_best_first_and_stop_at_the_first_mp4(self):
        _, seen = self._resolve(VIDTUBE_PAGES)
        self.assertEqual(seen, ['https://down.vidtube.one/d/abc.html',
                                'https://down.vidtube.one/d/abc_x.html',
                                'https://down.vidtube.one/d/abc_h.html'])

    def test_hls_only_is_handed_over_when_no_variant_has_an_mp4(self):
        pages = dict(VIDTUBE_PAGES, **{'https://down.vidtube.one/d/abc_h.html': '<p>no link</p>',
                                       'https://down.vidtube.one/d/abc_l.html': '<p>no link</p>'})
        link, _ = self._resolve(pages)
        self.assertTrue(link.startswith(HLS_CDN + '|'), link)
        self.assertIn('&verifypeer=false', link)

    def test_single_page_with_a_direct_mp4_still_works(self):
        pages = {'https://down.vidtube.one/d/abc.html': '<a href="https://cdn.example/one.mp4?t=9">download</a>'}
        link, _ = self._resolve(pages)
        self.assertTrue(link.startswith('https://cdn.example/one.mp4?t=9|'), link)

    def test_nothing_playable_gives_an_empty_result(self):
        pages = {'https://down.vidtube.one/d/abc.html': '<p>removed</p>'}
        link, _ = self._resolve(pages)
        self.assertIsNone(link)  # None hands the URL to ResolveURL, as before

    def test_jwplayer_file_entries_are_found_too(self):
        pages = {'https://down.vidtube.one/d/abc.html':
                 '<script>jwplayer().setup({file: "%s", type: "hls"});</script>' % HLS_CDN}
        link, _ = self._resolve(pages)
        self.assertTrue(link.startswith(HLS_CDN + '|'), link)

    def test_amp_escaped_links_are_unescaped(self):
        pages = {'https://down.vidtube.one/d/abc.html': '<a href="https://cdn.example/a.mp4?t=1&amp;e=2">x</a>'}
        link, _ = self._resolve(pages)
        self.assertTrue(link.startswith('https://cdn.example/a.mp4?t=1&e=2|'), link)


class IsVidTubeTests(unittest.TestCase):
    def setUp(self):
        (self.res,) = _fresh('resolvers')

    def test_vidtube_headers_are_recognised(self):
        self.assertTrue(self.res.is_vidtube(HLS_CDN + '|User-Agent=UA' + UA_HEADERS))

    def test_other_hosts_are_not_vidtube(self):
        self.assertFalse(self.res.is_vidtube('https://cdn.example/a/master.m3u8|User-Agent=UA&Referer=https%3A%2F%2Fexample.com%2F'))

    def test_no_headers_is_not_vidtube(self):
        self.assertFalse(self.res.is_vidtube('https://cdn.example/a.mp4'))

    def test_fallback_vidtube_headers_are_recognised(self):
        (fb,) = _fresh('fallback')
        self.assertTrue(self.res.is_vidtube(HLS_CDN + fb.play_headers('https://down.vidtube.one/')))


class MediaLinksTests(unittest.TestCase):
    def setUp(self):
        (self.res,) = _fresh('resolvers')

    def test_mp4_and_m3u8_are_split_in_page_order(self):
        page = ('<a href="%s">a</a><a href="https://cdn.example/b.mp4">b</a>'
                '<a href="https://cdn.example/c.mp4?x=1">c</a>' % HLS_CDN)
        mp4, hls = self.res.media_links(page)
        self.assertEqual(mp4, ['https://cdn.example/b.mp4', 'https://cdn.example/c.mp4?x=1'])
        self.assertEqual(hls, [HLS_CDN])

    def test_empty_or_missing_page_gives_nothing(self):
        self.assertEqual(self.res.media_links(''), ([], []))
        self.assertEqual(self.res.media_links(None), ([], []))


class ListItemSetupTests(unittest.TestCase):
    def setUp(self):
        (self.items,) = _fresh('items')

    def _item(self, stream):
        return self.items.make_listitem(stream, 'Flywheel')

    def test_vidtube_hls_plays_direct_with_headers_and_no_inputstream(self):
        stream = HLS_CDN + '|User-Agent=UA' + UA_HEADERS
        li = self._item(stream)
        self.assertEqual(li.path, stream)
        self.assertNotIn('inputstream', li.props)
        self.assertFalse([k for k in li.props if k.startswith('inputstream.adaptive')], li.props)
        self.assertIsNone(li.mime)

    def test_other_host_hls_keeps_the_inputstream_setup(self):
        stream = 'https://cdn.example/a/master.m3u8|User-Agent=UA&Referer=https%3A%2F%2Fexample.com%2F'
        li = self._item(stream)
        self.assertEqual(li.props.get('inputstream'), 'inputstream.adaptive')
        self.assertEqual(li.mime, 'application/vnd.apple.mpegurl')
        self.assertIn('inputstream.adaptive.stream_headers', li.props)
        self.assertEqual(li.path, 'https://cdn.example/a/master.m3u8')

    def test_vidtube_mp4_plays_direct_with_headers(self):
        stream = MP4_CDN + '|User-Agent=UA' + UA_HEADERS
        li = self._item(stream)
        self.assertEqual(li.path, stream)
        self.assertNotIn('inputstream', li.props)

    def test_resolved_vidtube_hls_gets_the_direct_setup(self):
        (res,) = _fresh('resolvers')
        pages = dict(VIDTUBE_PAGES, **{'https://down.vidtube.one/d/abc_x.html': '<a href="%s">s</a>' % HLS_CDN,
                                       'https://down.vidtube.one/d/abc_h.html': '<p>none</p>',
                                       'https://down.vidtube.one/d/abc_l.html': '<p>none</p>'})
        stream = res.resolve('https://down.vidtube.one/embed-abc.html', fetch=lambda u, r='': pages.get(u, ''))
        (items,) = _fresh('items')
        li = items.make_listitem(stream, 'Flywheel')
        self.assertTrue(li.path.startswith(HLS_CDN + '|'), li.path)
        self.assertNotIn('inputstream', li.props)


if __name__ == '__main__':
    unittest.main()
