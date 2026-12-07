# -*- coding: utf-8 -*-
"""Tests for the pre-start stream checks: a link that is refused before playback (SSL error,
no connection, 404) must give way to the next candidate, and VidTube streams must carry the
Referer and Origin of the download page (the same headers the browser sent).

Run from the repo root:  python3 -m unittest discover -s tests -v
No Kodi needed: the Kodi modules are replaced by small fakes before the addon is imported.
"""
import importlib
import os
import socket
import sys
import types
import unittest
from unittest import mock
from urllib.error import URLError

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, 'plugin.video.matrixv3')
sys.path.insert(0, ADDON)

VIDTUBE_ORIGIN = 'https%3A%2F%2Fdown.vidtube.one%2F'

PLAYLIST = 'https://cdn.example/hls2/01/00084/x_,l,n,h,x,.urlset/master.m3u8?t=tok'
PLAYLIST_HEADERS = '|User-Agent=UA&Referer=' + VIDTUBE_ORIGIN + '&Origin=' + VIDTUBE_ORIGIN + '&verifypeer=false'


class _FakeResponse(object):
    def __init__(self, code, body=b''):
        self.code = code
        self.body = body

    def getcode(self):
        return self.code

    def read(self, n=-1):
        return self.body[:n] if n and n > 0 else self.body

    def close(self):
        pass


class _FakeParams(object):
    def __init__(self, values):
        self.values = values

    def get(self, key, default=''):
        return self.values.get(key, default)

    def require(self, key):
        return self.values[key]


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


class RefusedTests(unittest.TestCase):
    def setUp(self):
        (self.http,) = _fresh('http')

    def test_no_connection_and_errors_are_refused(self):
        for code in (0, -1, 403, 404, 500):
            self.assertTrue(self.http.refused(code), code)

    def test_opened_streams_are_not_refused(self):
        for code in (200, 206):
            self.assertFalse(self.http.refused(code), code)


class FallbackHeaderTests(unittest.TestCase):
    def setUp(self):
        (self.fb,) = _fresh('fallback')

    def test_vidtube_gets_origin_and_referer(self):
        h = self.fb.play_headers('https://down.vidtube.one/')
        self.assertIn('&Referer=' + VIDTUBE_ORIGIN, h)
        self.assertIn('&Origin=' + VIDTUBE_ORIGIN, h)

    def test_vidtube_play_headers_skip_certificate_check(self):
        h = self.fb.play_headers('https://down.vidtube.one/')
        self.assertTrue(h.startswith('|'), h)
        self.assertIn('&verifypeer=false', h)

    def test_other_hosts_keep_referer_only(self):
        h = self.fb.play_headers('https://example.com/')
        self.assertIn('&Referer=', h)
        self.assertNotIn('Origin', h)

    def test_other_hosts_do_not_skip_certificate_check(self):
        h = self.fb.play_headers('https://example.com/')
        self.assertNotIn('verifypeer', h)

    def test_probe_skips_certificate_check_only_for_vidtube(self):
        # الـprobe قبل التشغيل لازم يفحص بنفس الهيدرز: verifypeer=false = سياق من غير فحص شهادة
        http = self.fb.http
        seen = []

        def fake_open(req, timeout=8, context=None):
            seen.append(context)
            raise ConnectionError('test: no network')  # probe بيرجّع 0 (مش مرفوض بالخطأ)
        with mock.patch.object(http, '_probe_open', side_effect=fake_open):
            http.probe('https://cdn.example/a/master.m3u8' + self.fb.play_headers('https://down.vidtube.one/'))
            http.probe('https://cdn.example/a/master.m3u8' + self.fb.play_headers('https://example.com/'))
        self.assertIsNotNone(seen[0])
        self.assertIsNone(seen[1])

    def test_refused_first_link_gives_way_to_the_next_one(self):
        page = ('<script>jwplayer().setup({sources:[{file: "https://cdn1.example/a/master.m3u8"},'
                '{file: "https://cdn2.example/b/master.m3u8"}]});</script>')
        seen = []

        def fetch(url, referer=''):
            return page

        def probe(stream):
            seen.append(stream.split('|')[0])
            return 0 if 'cdn1' in stream else 200
        with mock.patch.object(self.fb.http, 'probe', side_effect=probe):
            link = self.fb.resolve('https://down.vidtube.one/embed-abc.html', fetch=fetch)
        self.assertTrue(link.startswith('https://cdn2.example/b/master.m3u8|'), link)
        self.assertIn('&Origin=' + VIDTUBE_ORIGIN, link)
        self.assertIn('&verifypeer=false', link)
        self.assertEqual(seen, ['https://cdn1.example/a/master.m3u8', 'https://cdn2.example/b/master.m3u8'])

    def test_all_refused_keeps_the_first_link(self):
        page = '<script>{file: "https://cdn1.example/a/master.m3u8"},{file: "https://cdn2.example/b/master.m3u8"}</script>'
        with mock.patch.object(self.fb.http, 'probe', return_value=0):
            link = self.fb.resolve('https://down.vidtube.one/embed-abc.html', fetch=lambda u, r='': page)
        self.assertTrue(link.startswith('https://cdn1.example/a/master.m3u8|'), link)


class ProbeTimeoutTests(unittest.TestCase):
    def setUp(self):
        (self.http,) = _fresh('http')

    def test_timed_out_playlist_probe_counts_as_refused(self):
        def fake_open(req, timeout=8, context=None):
            raise socket.timeout('timed out')
        with mock.patch.object(self.http, '_probe_open', side_effect=fake_open):
            code = self.http.probe(PLAYLIST + PLAYLIST_HEADERS)
        self.assertEqual(code, self.http.SLOW)
        self.assertTrue(self.http.refused(code))

    def test_timeout_wrapped_in_url_error_counts_as_refused(self):
        def fake_open(req, timeout=8, context=None):
            raise URLError(socket.timeout('timed out'))
        with mock.patch.object(self.http, '_probe_open', side_effect=fake_open):
            self.assertTrue(self.http.refused(self.http.probe(PLAYLIST + PLAYLIST_HEADERS)))

    def test_probe_waits_at_most_ten_seconds(self):
        waits = []

        def fake_open(req, timeout=8, context=None):
            waits.append(timeout)
            raise socket.timeout('timed out')
        with mock.patch.object(self.http, '_probe_open', side_effect=fake_open):
            self.http.probe(PLAYLIST + PLAYLIST_HEADERS)
        self.assertEqual(waits, [10])

    def test_probe_fetches_the_playlist_kodi_plays_with_its_headers(self):
        seen = []

        def fake_open(req, timeout=8, context=None):
            seen.append(req)
            return _FakeResponse(200, b'#EXTM3U\n')
        with mock.patch.object(self.http, '_probe_open', side_effect=fake_open):
            self.assertEqual(self.http.probe(PLAYLIST + PLAYLIST_HEADERS), 200)
        req = seen[0]
        self.assertEqual(req.full_url, PLAYLIST)
        self.assertEqual(req.get_header('Origin'), 'https://down.vidtube.one/')
        self.assertEqual(req.get_header('Referer'), 'https://down.vidtube.one/')
        self.assertEqual(req.get_header('User-agent'), 'UA')
        self.assertFalse(req.has_header('Range'))

    def test_a_404_playlist_is_refused(self):
        def fake_open(req, timeout=8, context=None):
            from urllib.error import HTTPError
            raise HTTPError(req.full_url, 404, 'Not Found', {}, None)
        with mock.patch.object(self.http, '_probe_open', side_effect=fake_open):
            self.assertEqual(self.http.probe(PLAYLIST + PLAYLIST_HEADERS), 404)


class PlaybackRetryTests(unittest.TestCase):
    def setUp(self):
        (self.pb,) = _fresh('playback')

    def _streams(self, mapping):
        def stream_for(kind, url):
            return mapping.get(url, '')
        return stream_for

    def test_first_refused_then_next_one_plays(self):
        cands = [('A', 'tcserver', 'a'), ('B', 'tcserver', 'b'), ('C', 'tcserver', 'c')]
        streams = self._streams({'a': 'https://a.example/x.m3u8|h', 'b': 'https://b.example/x.m3u8|h'})
        with mock.patch.object(self.pb, '_stream_for', side_effect=streams), \
                mock.patch.object(self.pb.http, 'probe', side_effect=lambda s: 0 if 'a.example' in s else 200):
            self.assertEqual(self.pb.first_working(cands), ('B', 'https://b.example/x.m3u8|h'))

    def test_nothing_opens_gives_none(self):
        cands = [('A', 'tcserver', 'a'), ('B', 'tcserver', 'b')]
        streams = self._streams({'a': 'https://a.example/x.m3u8|h', 'b': 'https://b.example/x.m3u8|h'})
        with mock.patch.object(self.pb, '_stream_for', side_effect=streams), \
                mock.patch.object(self.pb.http, 'probe', return_value=404):
            self.assertIsNone(self.pb.first_working(cands))

    def test_timed_out_first_server_gives_way_to_the_next_one(self):
        cands = [('A', 'tcserver', 'a'), ('B', 'tcserver', 'b')]
        streams = self._streams({'a': 'https://a.example/x/master.m3u8|h', 'b': 'https://b.example/x/master.m3u8|h'})

        def fake_open(req, timeout=8, context=None):
            if 'a.example' in req.full_url:
                raise socket.timeout('timed out')
            return _FakeResponse(200, b'#EXTM3U\n')
        with mock.patch.object(self.pb, '_stream_for', side_effect=streams), \
                mock.patch.object(self.pb.http, '_probe_open', side_effect=fake_open):
            self.assertEqual(self.pb.first_working(cands), ('B', 'https://b.example/x/master.m3u8|h'))

    def test_tries_are_capped(self):
        cands = [('S%d' % i, 'tcserver', str(i)) for i in range(10)]
        calls = []

        def stream_for(kind, url):
            calls.append(url)
            return 'https://x.example/%s.m3u8|h' % url
        with mock.patch.object(self.pb, '_stream_for', side_effect=stream_for), \
                mock.patch.object(self.pb.http, 'probe', return_value=0):
            self.assertIsNone(self.pb.first_working(cands))
        self.assertEqual(len(calls), self.pb.RETRY_TRIES)


class TopCinemaServerRetryTests(unittest.TestCase):
    def setUp(self):
        (self.tc, self.pb) = _fresh('sites.topcinema', 'playback')

    def test_list_server_that_times_out_before_start_hands_over_to_the_next_of_the_title(self):
        spec_a = '1|0|https://site.example/watch/a'
        spec_b = '2|0|https://site.example/watch/a'
        servers = [('S1', 'tcserver', spec_a), ('S2', 'tcserver', spec_b)]
        streams = {spec_a: 'https://a.example/x/master.m3u8|h', spec_b: 'https://b.example/x/master.m3u8|h'}
        played = []

        def fake_open(req, timeout=8, context=None):
            if 'a.example' in req.full_url:
                raise socket.timeout('timed out')
            return _FakeResponse(200, b'#EXTM3U\n')
        p = _FakeParams({'spec': spec_a, 'page': 'https://site.example/watch/a'})
        with mock.patch.object(self.tc, '_stream_server', side_effect=lambda spec: streams.get(spec, '')), \
                mock.patch.object(self.tc, '_servers_for', return_value=servers), \
                mock.patch.dict(self.pb.STREAMERS, {'tcserver': lambda spec: streams.get(spec, '')}), \
                mock.patch.object(self.pb, 'start', side_effect=lambda stream, p, fallbacks=None: played.append(stream)), \
                mock.patch.object(self.pb.http, '_probe_open', side_effect=fake_open):
            self.tc.server(p)
        self.assertEqual(played, ['https://b.example/x/master.m3u8|h'])


class VidTubeResolverHeaderTests(unittest.TestCase):
    def setUp(self):
        (self.res,) = _fresh('resolvers')

    def test_mp4_from_download_page_carries_vidtube_referer_and_origin(self):
        pages = {
            'https://down.vidtube.one/d/abc.html': '<a href="/d/abc_x.html">1080p</a>',
            'https://down.vidtube.one/d/abc_x.html': '<a href="https://cdn.example/v.mp4?t=1">download</a>',
        }
        link = self.res.resolve('https://down.vidtube.one/embed-abc.html$$https://topcinema.example/',
                                fetch=lambda u, r='': pages.get(u, ''))
        self.assertTrue(link.startswith('https://cdn.example/v.mp4?t=1|'), link)
        self.assertIn('&Referer=' + VIDTUBE_ORIGIN, link)
        self.assertIn('&Origin=' + VIDTUBE_ORIGIN, link)
        self.assertIn('&verifypeer=false', link)
        self.assertNotIn('topcinema', link)


if __name__ == '__main__':
    unittest.main()
