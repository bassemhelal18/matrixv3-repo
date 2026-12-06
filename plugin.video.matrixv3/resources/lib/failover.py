# -*- coding: utf-8 -*-
"""failover.py - Auto: لو الرابط اتسلّم لـKodi وبعدين الفيديو وقع أو اتعلّق، بنجرّب السيرفر اللي بعده لنفس الحلقة.
Auto mode only. Kodi plays the link after the plugin has already returned, so this watches the player
in a thread. On a failure it resolves and checks the next server of the SAME episode and plays it at the
same place. Nothing here moves to another episode.
"""
import threading

from resources.lib import kodi, logsafe

START_LIMIT = 25  # ثانية: الفيديو لازم يبدأ في المدة دي
STALL_LIMIT = 20  # ثانية: الفيديو شغال والوقت واقف (مش متوقف بالإيد) = اتعلّق
POLL = 1
REASONS = {'error': 30255, 'late': 30256, 'stuck': 30257}  # جمل السبب اللي بتتقال للمستخدم


def watch(stream, label, rest, check, play, player=None, monitor=None):
    """يشغّل المراقبة في thread. rest = [(label, kind, url)] السيرفرات اللي بعد الحالي لنفس الحلقة.
    check(label, kind, url) -> رابط جاهز ولا '' ; play(stream) بيبدّل الفيديو لرابط تاني."""
    args = (stream, label, list(rest), check, play, player, monitor)
    threading.Thread(target=run, args=args).start()


def _watch_player():
    """Player بيسجّل لما Kodi يبلّغ إن التشغيل وقع (onPlayBackError)."""
    import xbmc

    class Watcher(xbmc.Player):
        errored = False

        def onPlayBackError(self):
            self.errored = True
    return Watcher()


def run(stream, label, rest, check, play, player=None, monitor=None):
    import xbmc
    monitor = monitor or xbmc.Monitor()
    player = player or _watch_player()
    while True:
        reason = _failure(stream, player, monitor)
        kodi.trace('failover: %s ended reason=%s' % (label, reason))
        if reason == 'aborted' or reason is None:
            return
        if reason == 'stuck':  # الفيديو كان شغال وبقى واقف: ماينفعش نبدّل السيرفر وسط التشغيل
            return
        kodi.log_error('failover: %s %s, trying the next server' % (label, reason))
        kodi.trace('failover: %s %s, next candidates=%s' % (label, reason, [l for l, _, _ in rest]))
        nxt = _next_working(rest, check)
        if not nxt:
            kodi.trace('failover: no next server worked for %s' % label)
            kodi.notify_error(kodi.t(30258) % (label, kodi.t(REASONS[reason])))
            return
        label, stream = nxt
        kodi.trace('failover: switching to %s host=%s at the same place' % (label, logsafe.host_of(stream)))
        player.errored = False
        play(stream)


def _same(player, base):
    try:
        return player.getPlayingFile().split('|')[0] == base
    except Exception:
        return False


def _paused(player):
    """xbmc.Player مفيهوش isPaused، فبنسأل Kodi نفسه إن الفيديو متوقف بالإيد."""
    try:
        import xbmc
        return bool(xbmc.getCondVisibility('Player.Paused'))
    except Exception:
        return False


def _failure(stream, player, monitor):
    """ترجع سبب الفشل ('error' / 'late' / 'stuck')، أو None لو الفيديو خلص أو وقفه المستخدم، أو 'aborted'."""
    base = stream.split('|')[0]
    kodi.trace('failover: watching host=%s' % logsafe.host_of(base))
    waited = still = 0
    started = False
    last = None
    while True:
        if monitor.waitForAbort(POLL):
            return 'aborted'
        if player.errored:
            return None if started else 'error'  # بعد ما الفيديو بدأ: ماينفعش نبدّل السيرفر وسط التشغيل
        if not (player.isPlayingVideo() and _same(player, base)):
            if started:
                return None  # وقف: المستخدم أو الفيديو خلص
            waited += POLL
            if waited >= START_LIMIT:
                return 'late'
            continue
        started = True
        now = player.getTime()
        if _paused(player) or now != last:
            still = 0
        else:
            still += POLL
        last = now
        if still >= STALL_LIMIT:
            return 'stuck'


def _next_working(rest, check):
    while rest:
        lab, kind, url = rest.pop(0)
        stream = check(lab, kind, url)
        if stream:
            return lab, stream
        kodi.log_error('failover: %s did not give a working link' % lab)
    return None
