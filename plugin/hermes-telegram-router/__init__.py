"""Telegram router 4.2.0 (source-visible, stdlib only).

Risk disclosures:
- pre_gateway_dispatch is FAIL-OPEN if the host loses/catches our hook callback.
- Private Hermes gateway methods are version-dependent. Installer tests capabilities.
- Approval is NOT a hard-dollar budget. Set OpenRouter's key spending limit.
- This hook is only for authorised Telegram private text, not voice/attachments.
"""
import asyncio
from collections.abc import MutableMapping
import copy
import logging
import secrets
import time
from .router_core import ROUTES, classify, native_switch_command

LOG = logging.getLogger('hermes-telegram-router')
PENDING_TTL = 300.0
# Attribute name defined by the host gateway.
_SOURCE_CHAT_ATTR = 'chat_id'
_pending = {}  # (user, chat): (expires, code, route_name, task)
_seen_followup = {}  # Short follow-ups only; premium requires a new approval.
FOLLOWUPS = {"continue", "continua", "prosegui", "next", "finish", "go on", "চালিয়ে যাও", "এগিয়ে যাও"}


def _identity(source):
    return (str(getattr(source, 'user_id', '') or ''), str(getattr(source, _SOURCE_CHAT_ATTR, '') or ''))


def _eligible(gateway, source):
    platform = getattr(source, 'platform', None)
    platform = str(getattr(platform, 'value', platform) or '').lower()
    chat_type = str(getattr(source, 'chat_type', '') or '').lower()
    if platform != 'telegram' or chat_type not in ('private', 'dm') or not all(_identity(source)):
        return False
    try:
        # The native gateway must agree that this sender is permitted, not just any DM.
        predicate = getattr(gateway, '_is_user_authorized_for_source', None)
        return callable(predicate) and predicate(source) is True
    except Exception:
        return False


def _capable(gateway):
    required = ('_handle_model_command', '_normalize_source_for_session_key',
                '_session_key_for_source', '_is_session_running',
                '_is_user_authorized_for_source', '_session_state',
                '_restore_session_model_override')
    return (all(callable(getattr(gateway, n, None)) for n in required)
            and isinstance(getattr(gateway, '_session_model_overrides', None), MutableMapping))


async def _notice(gateway, source, text):
    try:
        adapter = gateway.adapters.get(source.platform)
        if adapter is None:
            return False
        await adapter.send(getattr(source, _SOURCE_CHAT_ATTR), text)
        return True
    except Exception:
        LOG.exception('Could not send Telegram router notice')
        return False


def _undo_once(gateway, sid, snapshot):
    """Best-effort rollback of an attempted one-turn switch (not a host-enforced guarantee)."""
    try:
        gateway._restore_session_model_override(sid, snapshot)
        state = gateway._session_state(sid)
        conversation = getattr(state, 'conversation', None)
        if conversation is not None:
            conversation.one_turn_restore = None
        pending = getattr(gateway, '_pending_one_turn_model_restores', None)
        if isinstance(pending, MutableMapping):
            pending.pop(sid, None)
        return True
    except Exception:
        LOG.exception('Unable to roll back one-turn switch')
        return False


async def _switch_once(gateway, event, route):
    """Apply Hermes' native /model --once, verify model/provider/effort/restore armed."""
    if not _capable(gateway):
        return False, 'Hermes internals unavailable; no switch performed.'
    sid = None
    snapshot = None
    try:
        src = event.source
        normalized = await asyncio.to_thread(gateway._normalize_source_for_session_key, src)
        sid = gateway._session_key_for_source(normalized)
        if not isinstance(sid, str) or not sid or gateway._is_session_running(sid):
            return False, 'Busy or unrecognized session. Retry when Hermes is idle.'
        prior = gateway._session_model_overrides.get(sid)
        snapshot = {'had_override': prior is not None,
                    'override': dict(prior) if isinstance(prior, dict) else None}
        state = gateway._session_state(sid)
        if getattr(state.conversation, 'one_turn_restore', None):
            return False, 'Another one-turn model is pending. Finish that turn first.'
        synthetic = copy.copy(event)
        synthetic.text = native_switch_command(route)
        result = await gateway._handle_model_command(synthetic)
        after = gateway._session_model_overrides.get(sid) or {}
        armed = bool(getattr(gateway._session_state(sid).conversation, 'one_turn_restore', None))
        # Current Hermes stores reasoning effort in the applied runtime override.
        effort = after.get('reasoning_effort', after.get('reasoning'))
        if (after.get('model') == route.model and after.get('provider') == 'openrouter'
                and str(effort or '').lower() == route.effort and armed):
            return True, None
        restored = _undo_once(gateway, sid, snapshot)
        suffix = 'manual inspection required before next request' if not restored else 'nothing dispatched'
        LOG.warning('One-turn switch did not satisfy verification (%s)', suffix)
        return False, f'Model/effort/one-turn restore unverified ({suffix}).'
    except Exception as error:
        LOG.error('Switch exception %s', type(error).__name__)
        if sid and snapshot is not None:
            _undo_once(gateway, sid, snapshot)
        return False, 'Routing failed; task not released by router. Check gateway logs.'


async def inbound(event, gateway, **kwargs):
    if not ROUTES:
        return None  # Disabled configuration leaves the original event untouched.
    source = getattr(event, 'source', None)
    if source is None or bool(getattr(event, 'internal', False)) or not _eligible(gateway, source):
        return None  # Let Hermes do its own admission; plugin does not impersonate it.
    text = str(getattr(event, 'text', '') or '').strip()
    if not text:
        return None
    key = _identity(source)
    old = _pending.get(key)
    if old and old[0] <= time.monotonic():
        _pending.pop(key, None)
        old = None

    # Explicit high-friction confirmation, tied to the original task and this sender/chat.
    # Never silently forward a bare YES to the agent as an approval for API spending.
    parts = text.split()
    if old and parts and parts[0].upper() in ('YES', 'NO', 'CANCEL'):
        if len(parts) != 2 or parts[1] != old[1] or parts[0].upper() not in ('YES','NO','CANCEL'):
            await _notice(gateway, source, 'Use YES <code> or NO <code> from the pending prompt.')
            return {'action':'skip', 'reason':'invalid-premium-confirmation'}
        _pending.pop(key, None)
        if parts[0].upper() != 'YES':
            await _notice(gateway, source, 'Cancelled. No premium task dispatched.')
            return {'action':'skip', 'reason':'premium-cancelled'}
        _, _, name, task = old
        route = ROUTES[name]
        ok, reason = await _switch_once(gateway, event, route)
        if not ok:
            await _notice(gateway, source, 'STOP: ' + str(reason))
            return {'action':'skip', 'reason':'model-switch-not-verified'}
        _seen_followup[key] = name
        return {'action':'rewrite','text':task}

    # Reserved Hermes commands and existing approvals (e.g. /stop /approve /model) bypass routing.
    if text.startswith('/') and text.split(maxsplit=1)[0][1:].lower() not in ROUTES:
        return None
    if text.upper() in ('YES','NO','APPROVE','DENY'):
        return None
    route, task, explicit = classify(text)
    if route is None:
        return None
    if not task:
        examples = ', '.join(f'/{name} <task>' for name in list(ROUTES)[:3])
        await _notice(gateway, source, f'Send a configured command with a task: {examples}.')
        return {'action':'skip', 'reason':'empty-route-task'}
    if not explicit and task.casefold() in FOLLOWUPS and key in _seen_followup:
        route = ROUTES[_seen_followup[key]]
    _pending.pop(key, None)
    if not _capable(gateway):
        await _notice(gateway, source, 'STOP: router API not compatible. Task not routed.')
        return {'action':'skip', 'reason':'router-incompatible'}
    if route.premium:
        code = str(secrets.randbelow(900000) + 100000)
        _pending[key] = (time.monotonic()+PENDING_TTL, code, route.name, task)
        await _notice(gateway, source,
            f'Premium: {route.name}\nModel: {route.model}\n'
            f'Task: {task[:120]}\nConfirm within 5 minutes: YES {code}\n'
            f'Or cancel: NO {code}\n'
            'Approval is per task, NOT a monetary limit. OpenRouter hard spending limit required.')
        return {'action':'skip', 'reason':'awaiting-premium-approval'}
    ok, reason = await _switch_once(gateway, event, route)
    if not ok:
        await _notice(gateway, source, 'STOP: '+str(reason))
        return {'action':'skip','reason':'model-switch-not-verified'}
    _seen_followup[key] = route.name
    return {'action':'rewrite', 'text':task} if task != text else None


def register(ctx):
    ctx.register_hook('pre_gateway_dispatch', inbound)
