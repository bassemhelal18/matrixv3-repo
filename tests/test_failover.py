# -*- coding: utf-8 -*-
"""Tests for the playback watcher: it must not crash on a plain xbmc.Player (which has no
isPaused), a frozen video must count as stuck, and a paused video must not.

Run from the repo root:  python3 -m unittest discover -s tests -v
No Kodi needed: the Kodi modules are replaced by small fakes before the addon is imported.
"""
import importlib
import os
import sys
import types
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ADDON = os.path.join(ROOT, 'plugin.video.matrixv3')
sys.path.insert(0, ADDON)

STREAM = 'https://cdn.example.com/blade/ep8.m3u8|User-Agent=Mozilla'


class FakeXbmcPlayer(object):
    """Mirrors xbmc.Player: playback methods exist, isPaused does NOT (that was the bug)."""

    def __init__(self, playing=True, file=STREAM):
        self.playing = playing
        self.file = file
        self.clock = 0
        self.errored = False

    def isPlayingVideo(self):
        return self.playing

    def getPlayingFile(self):
        return self.file

    def getTime(self):
        return self.clock


class FakeMonitor(object):
    """waitForAbort is the poll: it runs a hook for each poll and aborts after `limit` polls."""

    def __init__(self, limit, hook=None):
        self.limit = limit
        self.hook = hook
        self.polls = 0

    def waitForAbort(self, seconds):
        self.polls += 1
        if self.hook:
            self.hook(self.polls)
        return self.polls > self.limit


def _fresh_failover(paused=False, with_visibility=True):
    for mod in [m for m in sys.modules if m == 'resources' or m.startswith('resources.')]:
        del sys.modules[mod]
    xbmc = types.ModuleType('xbmc')
    xbmc.LOGINFO = 1
    xbmc.LOGERROR = 4
    xbmc.log = lambda msg, level=0: None
    if with_visibility:
        xbmc.getCondVisibility = lambda cond: cond == 'Player.Paused' and paused
    sys.modules['xbmc'] = xbmc
    addon = types.ModuleType('xbmcaddon')

    class FakeAddon(object):
        def __init__(self, *a, **k):
            pass

        def getAddonInfo(self, key):
            return {'id': 'plugin.video.matrixv3', 'path': ADDON, 'profile': ADDON}.get(key, '')

        def getSetting(self, key):
            return ''
    addon.Addon = FakeAddon
    sys.modules['xbmcaddon'] = addon
    for name in ('xbmcgui', 'xbmcplugin', 'xbmcvfs'):
        sys.modules[name] = types.ModuleType(name)
    return importlib.import_module('resources.lib.failover')


class FailoverTests(unittest.TestCase):
    def setUp(self):
        self.fo = _fresh_failover()

    def test_fake_player_has_no_isPaused(self):
        self.assertFalse(hasattr(FakeXbmcPlayer, 'isPaused'))

    def test_playing_then_ended_is_not_a_failure(self):
        player = FakeXbmcPlayer()

        def hook(n):
            player.clock += 1
            if n == 5:
                player.playing = False
        monitor = FakeMonitor(limit=100, hook=hook)
        self.assertIsNone(self.fo._failure(STREAM, player, monitor))

    def test_frozen_video_is_stuck_without_raising(self):
        player = FakeXbmcPlayer()
        monitor = FakeMonitor(limit=200)
        self.assertEqual(self.fo._failure(STREAM, player, monitor), 'stuck')
        self.assertEqual(monitor.polls, self.fo.STALL_LIMIT + 1)

    def test_paused_video_is_not_stuck(self):
        self.fo = _fresh_failover(paused=True)
        player = FakeXbmcPlayer()
        monitor = FakeMonitor(limit=self.fo.STALL_LIMIT * 3)
        self.assertEqual(self.fo._failure(STREAM, player, monitor), 'aborted')

    def test_missing_visibility_check_falls_back_to_time_only(self):
        self.fo = _fresh_failover(with_visibility=False)
        player = FakeXbmcPlayer()
        monitor = FakeMonitor(limit=200)
        self.assertEqual(self.fo._failure(STREAM, player, monitor), 'stuck')

    def test_player_error_is_reported(self):
        player = FakeXbmcPlayer()
        player.errored = True
        monitor = FakeMonitor(limit=10)
        self.assertEqual(self.fo._failure(STREAM, player, monitor), 'error')

    def test_error_after_playback_started_does_not_switch(self):
        player = FakeXbmcPlayer()

        def hook(n):
            player.clock += 1
            if n == 3:
                player.errored = True
        monitor = FakeMonitor(limit=100, hook=hook)
        self.assertIsNone(self.fo._failure(STREAM, player, monitor))

    def test_run_never_switches_when_stuck_after_start(self):
        player = FakeXbmcPlayer()
        calls = []
        monitor = FakeMonitor(limit=200)
        self.fo.run(STREAM, 'first', [('second', 'play', 'https://x.example/2')],
                    lambda l, k, u: calls.append(('check', l)) or 'https://cdn.example.com/2.m3u8',
                    lambda s: calls.append(('play', s)),
                    player=player, monitor=monitor)
        self.assertEqual(calls, [])

    def test_run_still_switches_on_error_before_start(self):
        player = FakeXbmcPlayer(playing=False)
        player.errored = True
        calls = []
        monitor = FakeMonitor(limit=10)
        self.fo.run(STREAM, 'first', [('second', 'play', 'https://x.example/2')],
                    lambda l, k, u: 'https://cdn.example.com/2.m3u8',
                    lambda s: calls.append(s),
                    player=player, monitor=monitor)
        self.assertEqual(calls, ['https://cdn.example.com/2.m3u8'])


if __name__ == '__main__':
    unittest.main()
