"""Deterministic routing from a local JSON file. Standard library only."""
from __future__ import annotations

import json
import logging
import os
from pathlib import Path
import re
import stat
from dataclasses import dataclass
from types import MappingProxyType

LOG = logging.getLogger('hermes-telegram-router')
ROUTE_NAME = re.compile(r'[a-z][a-z0-9-]{1,20}')
# Keep the named Hermes commands and existing approval commands outside routing.
RESERVED = frozenset(('model', 'help', 'start', 'stop', 'new', 'reset', 'status',
                      'approve', 'deny', 'cancel'))
MODEL_NAME = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9._/-]*(?::[a-zA-Z0-9][a-zA-Z0-9._-]*)*')
EFFORT_NAME = re.compile(r'[a-z][a-z-]{0,20}')


@dataclass(frozen=True)
class Route:
    name: str
    model: str
    effort: str
    premium: bool


@dataclass(frozen=True)
class Settings:
    routes: MappingProxyType
    explicit: re.Pattern | None
    matchers: tuple
    fallback: str | None


INACTIVE = Settings(MappingProxyType({}), None, (), None)


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON key')
        result[key] = value
    return result


def _check_data(value):
    if isinstance(value, str) and value.strip() == 'REPLACE_ME':
        raise ValueError('replace all placeholder values before enabling routing')
    if isinstance(value, dict):
        for key, item in value.items():
            _check_data(key)
            _check_data(item)
    elif isinstance(value, list):
        for item in value:
            _check_data(item)


def _strings(raw, field):
    if not isinstance(raw, list) or not all(isinstance(s, str) and s.strip() for s in raw):
        raise ValueError(f'{field} must be a list of non-empty strings')
    return raw


def _parse(raw):
    if not isinstance(raw, dict) or set(raw) - {'routes', 'match_order', 'fallback'}:
        raise ValueError('expected an object containing routes and optional match_order/fallback')
    _check_data(raw)
    items = raw.get('routes')
    if not isinstance(items, dict) or not items:
        raise ValueError('routes must be a non-empty object')
    routes, matchers = {}, {}
    for name, row in items.items():
        if not ROUTE_NAME.fullmatch(name) or name in RESERVED:
            raise ValueError('invalid or reserved route name')
        if not isinstance(row, dict) or set(row) - {'model', 'effort', 'premium', 'keywords', 'pattern', 'contains'}:
            raise ValueError('invalid route object')
        model, effort, premium = row.get('model'), row.get('effort'), row.get('premium', True)
        if not isinstance(model, str) or not MODEL_NAME.fullmatch(model):
            raise ValueError('model must be one non-empty model identifier')
        if not isinstance(effort, str) or not EFFORT_NAME.fullmatch(effort):
            raise ValueError('effort must be one lower-case reasoning identifier')
        if type(premium) is not bool:
            raise ValueError('premium must be a JSON boolean if supplied')
        routes[name] = Route(name, model, effort, premium)
        words = _strings(row.get('keywords', []), 'keywords')
        contains = tuple(x.casefold() for x in _strings(row.get('contains', []), 'contains'))
        custom = row.get('pattern', '')
        if not isinstance(custom, str):
            raise ValueError('pattern must be a regular-expression string')
        branches = [re.escape(x) for x in words] + ([custom] if custom else [])
        pattern = re.compile(r'(?<!\w)(?:' + '|'.join(branches) + r')(?!\w)', re.I) if branches else None
        matchers[name] = (name, pattern, contains)
    order = _strings(raw.get('match_order', list(routes)), 'match_order')
    if len(set(order)) != len(order) or any(x not in routes for x in order):
        raise ValueError('match_order must reference unique loaded routes')
    fallback = raw.get('fallback')
    if fallback is not None and (not isinstance(fallback, str) or fallback not in routes):
        raise ValueError('fallback must be null or a loaded route name')
    explicit = re.compile(r'^\s*/(' + '|'.join(map(re.escape, routes)) + r')(?=\s|$)', re.I)
    return Settings(MappingProxyType(routes), explicit, tuple(matchers[name] for name in order), fallback)


def load_config(path=None):
    """Read configuration once; a missing or invalid file disables the whole router."""
    try:
        if path is None:
            override = os.environ.get('HERMES_TG_ROUTER_CONFIG')
            path = Path(override).expanduser() if override is not None else Path(__file__).with_name('routes.json')
        path = Path(path)
        # Bound local input size; do not read directories or streaming devices.
        if not stat.S_ISREG(path.stat().st_mode):
            raise ValueError('configuration is not a regular file')
        with path.open('rb') as stream:
            payload = stream.read(262145)
        if len(payload) > 262144:
            raise ValueError('file exceeds 256 KiB')
        return _parse(json.loads(payload.decode('utf-8'), object_pairs_hook=_unique_pairs))
    except FileNotFoundError:
        LOG.warning('Router inactive: route configuration file is missing; messages pass through unchanged.')
    except (OSError, ValueError, RecursionError, re.error, RuntimeError) as error:
        # Do not log paths, model names or raw JSON.
        reason = str(error) if type(error) is ValueError else type(error).__name__
        LOG.warning('Router inactive: invalid route configuration (%s); messages pass through unchanged.', reason)
    return INACTIVE


CONFIG = load_config()
ROUTES = CONFIG.routes
EXPLICIT = CONFIG.explicit


def classify(text: str, config=None):
    """Return route, clean task, explicit. Unknown native slash commands pass through."""
    config = CONFIG if config is None else config
    raw = (text or '').strip()
    if not raw or not config.routes:
        return None, raw, False
    match = config.explicit.match(raw)
    if match:
        name = match.group(1).lower()
        return config.routes[name], raw[match.end():].strip(), True
    if raw.startswith('/'):
        return None, raw, False
    low = raw.casefold()
    for name, pattern, contains in config.matchers:
        if (pattern is not None and pattern.search(raw)) or any(word in low for word in contains):
            return config.routes[name], raw, False
    return config.routes.get(config.fallback), raw, False


def native_switch_command(route: Route):
    # This is the same parser used by Telegram's native /model command.
    return f'/model {route.model} --provider openrouter --reasoning {route.effort} --once'
