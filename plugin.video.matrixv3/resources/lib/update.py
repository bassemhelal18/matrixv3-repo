# -*- coding: utf-8 -*-
"""update.py - تحديث تلقائي من GitHub (مقفول افتراضيًا).
Auto-update from GitHub, same idea as V2's updateManager but small and
OFF by default. Two independent switches in the settings:
  update.self       -> update MatrixV3 from the repo in update.repo
  update.resolveurl -> update ResolveURL from Gujal00/ResolveURL (master)
V3 installs ONLY into plugin.video.matrixv3; it can never touch V2.
Reading public GitHub needs no approval; pushing to a repo does.
"""
import json
import os
import zipfile
from io import BytesIO

from resources.lib import http, kodi

GITHUB_API = 'https://api.github.com/repos/%s/commits/%s'
GITHUB_ZIP = 'https://api.github.com/repos/%s/zipball/%s'
RESOLVEURL_REPO = 'Gujal00/ResolveURL'
RESOLVEURL_BRANCH = 'master'


def _latest_sha(repo, branch):
    raw = http.fetch(GITHUB_API % (repo, branch), timeout=15)
    return json.loads(raw).get('sha', '')


def _marker_path(name):
    return os.path.join(kodi.profile_path(), 'update_%s.sha' % name)


def _read_marker(name):
    try:
        with open(_marker_path(name), encoding='ascii') as f:
            return f.read().strip()
    except (IOError, OSError):
        return ''


def _write_marker(name, sha):
    try:
        with open(_marker_path(name), 'w', encoding='ascii') as f:
            f.write(sha)
    except (IOError, OSError):
        pass


def _install_zip(repo, branch, target_dir):
    """ينزّل zipball ويفكّه فوق مجلد الإضافة."""
    raw = http.fetch_binary(GITHUB_ZIP % (repo, branch), timeout=60)
    z = zipfile.ZipFile(BytesIO(raw))
    roots = {n.split('/')[0] for n in z.namelist() if '/' in n}
    root = sorted(roots)[0] if roots else ''
    for n in z.namelist():
        rel = n[len(root):].lstrip('/') if root and n.startswith(root) else n
        if not rel or n.endswith('/'):
            continue
        dest = os.path.join(target_dir, rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with z.open(n) as src, open(dest, 'wb') as out:
            out.write(src.read())


def _update_one(name, repo, branch, target_dir, silent):
    try:
        sha = _latest_sha(repo, branch)
        if not sha:
            raise http.FetchError(repo, 'empty commit list')
        if sha == _read_marker(name):
            if not silent:
                kodi.notify('MatrixV3', kodi.t(30063))  # مفيش تحديث
            return False
        _install_zip(repo, branch, target_dir)
        _write_marker(name, sha)
        kodi.notify('MatrixV3', kodi.t(30061) % sha[:7])  # اتحدث لـ
        return True
    except Exception as e:
        kodi.log_error('update %s failed: %s' % (name, e))
        if not silent:
            kodi.notify_error(kodi.t(30062))  # التحديث فشل
        return False


def check_updates(silent=True):
    """يتنادى عند فتح الإضافة. لا يعمل أي طلب لو المفاتيح مقفولة."""
    if kodi.setting('update.self', 'false') == 'true':
        repo = kodi.setting('update.repo', 'bassemhelal18/plugin.video.matrixv3')
        branch = kodi.setting('update.branch', 'main')
        _update_one('self', repo, branch, kodi.addon_path(), silent)
    if kodi.setting('update.resolveurl', 'false') == 'true':
        target = os.path.join(kodi.addons_dir(), 'script.module.resolveurl')
        _update_one('resolveurl', RESOLVEURL_REPO, RESOLVEURL_BRANCH, target, silent)
