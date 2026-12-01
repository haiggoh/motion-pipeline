"""In-app update notice (0.8.11): GitHub's latest release is checked at most once a day
(result cached in the config dir) and, when newer than the running version, the menu shows
'motion-pipeline X is available — run: brew update && brew upgrade motion-pipeline'
(text approved 2026-11-30). Silent when offline: every failure path returns None and
never raises, and a fresh cache is answered without any network call."""
import json
import os
import time
import urllib.request

REPO = 'haiggoh/motion-pipeline'
LATEST_URL = f'https://api.github.com/repos/{REPO}/releases/latest'
CACHE_FILE = 'update-check.json'
CACHE_TTL = 24 * 3600   # at most once a day


def parse_version(tag):
    """'v0.8.11' -> (0, 8, 11); anything unparseable -> None."""
    parts = str(tag).strip().lstrip('v').split('.')
    try:
        return tuple(int(p) for p in parts)
    except ValueError:
        return None


def is_newer(tag, current):
    a, b = parse_version(tag), parse_version(current)
    return a is not None and b is not None and a > b


def _fetch_latest_tag(timeout=3.0):
    req = urllib.request.Request(LATEST_URL,
                                 headers={'Accept': 'application/vnd.github+json',
                                          'User-Agent': 'motion-pipeline'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)['tag_name']


def _cache_path():
    from . import config
    return os.path.join(config.config_dir(), CACHE_FILE)


def latest_release(now=None, fetch=None):
    """The newest release tag, or None when offline/unknown. Never raises."""
    now = time.time() if now is None else now
    fetch = fetch or _fetch_latest_tag
    try:
        p = _cache_path()
        try:
            with open(p, encoding='utf-8') as f:
                c = json.load(f)
            if now - float(c.get('ts', 0)) < CACHE_TTL and c.get('tag'):
                return c['tag']
        except (OSError, ValueError, TypeError):
            pass   # missing/garbage cache -> fetch
        tag = fetch()
        if not tag:
            return None
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + '.tmp', 'w', encoding='utf-8') as f:
                json.dump({'ts': now, 'tag': tag}, f)
            os.replace(p + '.tmp', p)
        except OSError:
            pass   # read-only config dir: just don't cache
        return tag
    except Exception:
        return None   # offline / API change — silent by design
