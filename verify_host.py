"""Hermes Telegram Router 4.2.0: explicit, read-mostly Hermes compatibility test; does NOT invoke model API or bot.

Unlike --check, this imports installed Hermes Python modules. Run only after static review.
"""
import importlib
import inspect
import sys
from pathlib import Path

if len(sys.argv) != 2:
    raise RuntimeError("Expected validated Hermes source-root path")
root = Path(sys.argv[1])
if not (root / "gateway/run.py").is_file() or not (root / "hermes_cli/model_switch.py").is_file():
    raise RuntimeError("Hermes source root incomplete")
sys.path.insert(0, str(root))

checks = {
    'GatewayRunner': ('gateway.run', 'GatewayRunner'),
    'Model switch parser': ('hermes_cli.model_switch', 'parse_model_switch_args'),
}
resolved = {}
for title, (module, attr) in checks.items():
    obj = getattr(importlib.import_module(module), attr)
    resolved[attr] = obj
    print('OK', title)
runner = resolved['GatewayRunner']
methods = ('_handle_model_command', '_normalize_source_for_session_key',
           '_session_key_for_source', '_is_session_running',
           '_is_user_authorized_for_source', '_session_state',
           '_restore_session_model_override')
for item in methods:
    if not callable(getattr(runner, item, None)):
        raise RuntimeError('STOP: missing gateway method '+item)
print('OK gateway private method names',len(methods))
parse = resolved['parse_model_switch_args']
plugin_dir = Path(__file__).resolve().parent / 'plugin' / 'hermes-telegram-router'
core_spec = importlib.util.spec_from_file_location('hermes_telegram_router_host_core', plugin_dir / 'router_core.py')
if core_spec is None or core_spec.loader is None:
    raise RuntimeError('STOP: router source unavailable')
core = importlib.util.module_from_spec(core_spec)
sys.modules[core_spec.name] = core
core_spec.loader.exec_module(core)
if not core.ROUTES:
    raise RuntimeError('STOP: populate valid routes before verifying the host')
for route in core.ROUTES.values():
    spec = core.native_switch_command(route).removeprefix('/model ')
    req=parse(spec)
    if (getattr(req,'errors',()) or not getattr(req,'is_once',False)
            or getattr(req,'is_session',False) or getattr(req,'explicit_provider',None) != 'openrouter'):
        raise RuntimeError('STOP: /model parsing incompatibility for configured route '+route.name)
print('OK --once and reasoning parser')
# Directly inspect the actual local implementation, not online examples.
method_src=inspect.getsource(runner._handle_model_command)
if ('once' not in method_src and 'one_turn' not in method_src):
    raise RuntimeError('STOP: one-turn switch implementation not statically evidenced')
method_src=inspect.getsource(runner._restore_session_model_override)
if not method_src.strip():
    raise RuntimeError('STOP: one-turn restoration method unreadable')
print('OK one-turn switch/restoration implementation present (NOT a live guarantee)')
print('HOST CONTRACT: STATIC PASS. This does NOT prove end-to-end Telegram compatibility.')
