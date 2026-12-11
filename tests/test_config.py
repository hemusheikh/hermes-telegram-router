"""Offline regression tests for inactive configuration and route validation."""
import asyncio
import importlib
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest import mock

import test_router as legacy

core = importlib.import_module('hermes_telegram_router_test.router_core')
hook = importlib.import_module('hermes_telegram_router_test.__init__')


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'routes.json'

    def file(self, raw):
        self.path.write_text(json.dumps(raw), encoding='utf-8')
        return core.load_config(self.path)

    def inactive(self, settings):
        self.assertFalse(settings.routes)
        self.assertIsNone(settings.explicit)
        event = legacy.Event('  /research keep original text  ')
        gateway = legacy.MockGateway()
        with mock.patch.object(hook, 'ROUTES', settings.routes):
            self.assertIsNone(asyncio.run(hook.inbound(event, gateway)))
        self.assertEqual(event.text, '  /research keep original text  ')
        self.assertEqual(gateway.sent, [])
        self.assertFalse(gateway._session_model_overrides)

    def test_missing_config(self):
        with mock.patch.dict(os.environ, {'HERMES_TG_ROUTER_CONFIG': str(self.path)}):
            with self.assertLogs(core.LOG, 'WARNING') as logs:
                config = core.load_config()
        self.assertIn('missing', logs.output[0])
        self.inactive(config)

    def test_invalid_json(self):
        self.path.write_text('{', encoding='utf-8')
        with self.assertLogs(core.LOG, 'WARNING') as logs:
            config = core.load_config(self.path)
        self.assertIn('invalid', logs.output[0])
        self.inactive(config)

    def test_forbidden_route(self):
        for name in ('model', 'help', 'start', 'stop', 'new', 'reset', 'status',
                     'approve', 'deny', 'cancel', 'A', 'a', 'uses_underscore'):
            with self.subTest(name=name), self.assertLogs(core.LOG, 'WARNING'):
                self.inactive(self.file({'routes': {name: {'model': 'sample/model', 'effort': 'low'}}}))

    def test_placeholder(self):
        with self.assertLogs(core.LOG, 'WARNING'):
            self.inactive(self.file({'routes': {'draft': {'model': 'REPLACE_ME', 'effort': 'low'}}}))
        with self.assertLogs(core.LOG, 'WARNING'):
            self.inactive(self.file({'routes': {
                'draft': {'model': 'sample/model', 'effort': 'low', 'keywords': ['REPLACE_ME']}}}))

    def test_default_premium(self):
        loaded = self.file({'routes': {'draft': {'model': 'sample/model', 'effort': 'low',
                                                'keywords': ['bozza']}}})
        self.assertTrue(core.classify('/draft a task', loaded)[0].premium)
        self.assertEqual(core.classify('scrivi una bozza', loaded)[0].name, 'draft')
        self.assertIsNone(core.classify('unmatched text', loaded)[0])
        self.assertIsNone(core.classify('/stop', loaded)[0])
        gateway = legacy.MockGateway()
        with mock.patch.object(hook, 'ROUTES', loaded.routes), mock.patch.object(core, 'CONFIG', loaded):
            result = asyncio.run(hook.inbound(legacy.Event('/draft safe test'), gateway))
        self.assertEqual(result['reason'], 'awaiting-premium-approval')
        self.assertFalse(gateway._session_model_overrides)
        hook._pending.clear()
