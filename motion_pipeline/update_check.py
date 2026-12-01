"""In-app update notice (0.8.11, TTL 1 h since 0.8.12): GitHub's latest release is checked at
most once per hour (result cached in the config dir; MP_UPDATE_CHECK_TTL=<seconds> overrides
the TTL and an invalid value raises loudly) and, when newer than the running version, the
menu shows 'motion-pipeline X is available — run: brew update && brew upgrade motion-pipeline'
(text approved 2026-11-30). Silent when offline: every failure path returns None and
never raises, and a fresh cache is answered without any network call."""
import json
import os
import time
import urllib.request

REPO = 'haiggoh/motion-pipeline'
LATEST_URL = f'https://api.github.com/repos/{REPO}/releases/latest'
CACHE_FILE = 'update-check.json'
CACHE_TTL = 3600   # 0.8.12: at most once an hour (was once a day in 0.8.11)
TTL_ENV = 'MP_UPDATE_CHECK_TTL'


def ttl_seconds():
    """The cache TTL in seconds. MP_UPDATE_CHECK_TTL set but invalid raises ValueError naming
    the variable — an explicit override must never silently fall back to the default."""
    raw = os.environ.get(TTL_ENV)
    if raw is None:
        return CACHE_TTL
    try:
        v = int(raw)
    except ValueError:
        raise ValueError(f'{TTL_ENV} is set but not an integer number of seconds: {raw!r}') from None
    if v <= 0:
        raise ValueError(f'{TTL_ENV} must be a positive number of seconds, got {raw!r}')
    return v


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
    """The newest release tag, or None when offline/unknown. Never raises — except the
    invalid MP_UPDATE_CHECK_TTL ValueError from ttl_seconds(), which is deliberately loud."""
    ttl = ttl_seconds()   # outside the try: an invalid override must not be swallowed
    now = time.time() if now is None else now
    fetch = fetch or _fetch_latest_tag
    try:
        p = _cache_path()
        try:
            with open(p, encoding='utf-8') as f:
                c = json.load(f)
            if now - float(c.get('ts', 0)) < ttl and c.get('tag'):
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
