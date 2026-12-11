"""Offline unit tests. Run with python3 -m unittest discover -s tests -v."""
import asyncio
from collections import UserDict
import importlib.util
import os
import pathlib
import sys
import types
import unittest
from unittest import mock

PKG=pathlib.Path(__file__).resolve().parents[1]/'plugin'/'hermes-telegram-router'
# Create an isolated package namespace for relative imports, without installing it.
pkg=types.ModuleType('hermes_telegram_router_test')
pkg.__path__=[str(PKG)]
sys.modules[pkg.__name__]=pkg
with mock.patch.dict(os.environ, {'HERMES_TG_ROUTER_CONFIG': str(pathlib.Path(__file__).with_name('fixtures') / 'routes.legacy.json')}):
    from hermes_telegram_router_test.router_core import ROUTES, classify, native_switch_command
    from hermes_telegram_router_test.__init__ import inbound

class Source:
    platform='telegram'
    chat_type='private'
    user_id='123'
    chat_id='456'

class Event:
    source=Source()
    internal=False
    def __init__(self, text): self.text=text

class MockGateway:
    def __init__(self):
        self._session_model_overrides={}
        self.state=types.SimpleNamespace(conversation=types.SimpleNamespace(one_turn_restore=None))
        self.sent=[]
        self.adapters={'telegram':types.SimpleNamespace(send=self.send)}
    async def send(self, chat_ref, text): self.sent.append(text)
    def _is_user_authorized_for_source(self, src): return True
    def _normalize_source_for_session_key(self, src): return src
    def _session_key_for_source(self, src): return 'SID'
    def _is_session_running(self, sid): return False
    def _session_state(self, sid): return self.state
    def _restore_session_model_override(self, sid, snap):
        if snap['had_override']: self._session_model_overrides[sid]=snap['override']
        else: self._session_model_overrides.pop(sid,None)
    async def _handle_model_command(self, event):
        t=event.text.split()
        assert '--once' in t and '--session' not in t
        self.state.conversation.one_turn_restore={'had_override':False,'override':None}
        self._session_model_overrides['SID']={'model': t[1], 'provider':'openrouter','reasoning_effort':t[t.index('--reasoning')+1]}
        return 'ok'

class RoutingTests(unittest.TestCase):
    def test_collision(self):
        for s in ('inspect the repo','fix the spec file','fix bash syntax error','specification inspect'):
            self.assertEqual(classify(s)[0].name,'code')
    def test_explicit(self):
        self.assertEqual(classify('/legal Review PEC')[0].name,'legal')
        self.assertEqual(classify('/code contratto widget')[0].name,'code')
        self.assertEqual(classify('/model blah')[0],None)
        self.assertEqual(classify('/legal')[1],'')
    def test_bengali(self):
        self.assertEqual(classify('আমার আইনি মামলা দেখ')[0].name,'legal')
        self.assertEqual(classify('পাইথন কোড লেখ')[0].name,'code')
    def test_word_boundaries(self):
        self.assertEqual(classify('metadata syntax')[0].name, 'code')
        self.assertEqual(classify('pay my tax')[0].name, 'finance')
    def test_once(self):
        self.assertIn('--once',native_switch_command(ROUTES['legal']))
        self.assertNotIn('--session',native_switch_command(ROUTES['legal']))
        self.assertIn('--provider openrouter',native_switch_command(ROUTES['legal']))
    def test_cheap(self):
        g=MockGateway(); result=asyncio.run(inbound(Event('/code inspect'),g))
        self.assertEqual(result['action'],'rewrite')
        self.assertEqual(g._session_model_overrides['SID']['model'], ROUTES['code'].model)
        self.assertEqual(g._session_model_overrides['SID']['reasoning_effort'],'high')
    def test_legacy_model_overrides_mapping_view(self):
        g=MockGateway()
        g._session_model_overrides=UserDict()
        response=asyncio.run(inbound(Event('/code inspect'),g))
        self.assertEqual(response['action'],'rewrite')

    def test_approval(self):
        g=MockGateway()
        response=asyncio.run(inbound(Event('/legal Review my PEC'),g))
        self.assertEqual(response['action'],'skip')
        self.assertNotIn('SID',g._session_model_overrides)
        code=g.sent[-1].split('YES ')[-1].split('\n')[0]
        response=asyncio.run(inbound(Event('YES '+code),g))
        self.assertEqual(response['action'],'rewrite')
        self.assertEqual(response['text'],'Review my PEC')
        self.assertEqual(g._session_model_overrides['SID']['model'],ROUTES['legal'].model)
    def test_wrong_code(self):
        g=MockGateway(); asyncio.run(inbound(Event('/legal contract'),g))
        response=asyncio.run(inbound(Event('YES 999999'),g))
        self.assertEqual(response['action'],'skip')
        self.assertNotIn('SID',g._session_model_overrides)
    def test_native_slash_bypass(self):
        g=MockGateway(); self.assertIsNone(asyncio.run(inbound(Event('/stop'),g)))
    def test_not_dm(self):
        g=MockGateway(); event=Event('legal PEC'); event.source=types.SimpleNamespace(platform='telegram',chat_type='group',user_id='123',chat_id='456')
        self.assertIsNone(asyncio.run(inbound(event,g)))
    def test_unauthorized(self):
        g=MockGateway(); g._is_user_authorized_for_source=lambda s: False
        self.assertIsNone(asyncio.run(inbound(Event('legal'),g)))
    def test_effort_mismatch_rollback(self):
        g=MockGateway()
        async def bad(event):
            await MockGateway._handle_model_command(g,event)
            g._session_model_overrides['SID']['reasoning_effort']='medium'
        g._handle_model_command=bad
        response=asyncio.run(inbound(Event('/code inspect'),g))
        self.assertEqual(response['action'],'skip')
        self.assertNotIn('SID',g._session_model_overrides)
        self.assertIsNone(g.state.conversation.one_turn_restore)

if __name__=='__main__': unittest.main()
