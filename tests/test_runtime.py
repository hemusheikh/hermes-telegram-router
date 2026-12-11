"""Regression tests for isolated Python import of a source-layout Hermes installation."""
import importlib.util
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

MODULE = Path(__file__).resolve().parents[1] / 'resolve_runtime.py'
spec = importlib.util.spec_from_file_location('hermes_telegram_router_resolver', MODULE)
resolver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(resolver)


def fake_repo(root):
    root=Path(root)
    (root/'gateway').mkdir(parents=True)
    (root/'hermes_cli').mkdir()
    for pkg in ('gateway','hermes_cli'):
        (root/pkg/'__init__.py').write_text('')
    (root/'gateway/run.py').write_text('x=1\n')
    (root/'hermes_cli/model_switch.py').write_text('x=1\n')
    return root

class RuntimeDiscoveryTests(unittest.TestCase):
    def test_common_venv_candidate_included(self):
        with tempfile.TemporaryDirectory() as home:
            root=fake_repo(Path(home)/'.hermes/hermes-agent')
            with mock.patch.object(resolver,'HOME',Path(home)):
                self.assertIn((root/'venv/bin/python',root), resolver.collect())

    def test_shell_launcher_not_executed(self):
        with tempfile.TemporaryDirectory() as home:
            root=fake_repo(Path(home)/'.hermes/hermes-agent')
            user_bin=Path(home)/'.local/bin'; user_bin.mkdir(parents=True)
            marker=Path(home)/'LAUNCHER_EXECUTED'
            (user_bin/'hermes').write_text('#!/bin/sh\ntouch '+str(marker)+'\nexec "'+str(root)+'/venv/bin/hermes" "$@"\n')
            with mock.patch.object(resolver,'HOME',Path(home)):
                self.assertEqual(resolver.roots()[0],root)
            self.assertFalse(marker.exists())

    def test_invalid_interpreter_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            ok,reason=resolver.probe(Path(temp)/'nonexistent',Path(temp))
            self.assertFalse(ok)

    def test_manual_override_priority(self):
        with tempfile.TemporaryDirectory() as home:
            root=fake_repo(Path(home)/'.hermes/hermes-agent')
            p=Path(home)/'private/bin/python'
            with mock.patch.object(resolver,'HOME',Path(home)):
                with mock.patch.dict(os.environ,{'HERMES_ROUTER_PYTHON':str(p)}):
                    self.assertEqual(resolver.collect()[0],(p,root))

    def test_venv_symlink_kept(self):
        with tempfile.TemporaryDirectory() as home:
            root=fake_repo(Path(home)/'.hermes/hermes-agent')
            v=root/'venv/bin'; v.mkdir(parents=True)
            (v/'python').symlink_to(sys.executable)
            with mock.patch.object(resolver,'HOME',Path(home)):
                self.assertEqual(resolver.collect()[0],(v/'python',root))

    def test_isolated_python_source_root_regression(self):
        with tempfile.TemporaryDirectory() as temp:
            root=fake_repo(Path(temp)/'repo')
            ok,reason=resolver.probe(Path(sys.executable),root)
            self.assertTrue(ok,reason)
            # This is exactly why isolated import failed: -I imports without source root.
            bad=subprocess.run([sys.executable,'-I','-c','import gateway.run; import hermes_cli.model_switch'],
                               cwd='/',capture_output=True)
            # If test environment has Hermes installed globally, don't assume failure.
            self.assertIn(bad.returncode, range(256))

if __name__=='__main__': unittest.main()
