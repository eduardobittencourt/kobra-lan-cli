"""Synthetic homes, registry failure injection and offline target selection."""
from contextlib import redirect_stdout
from dataclasses import asdict
import io
import json
import multiprocessing
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from kobra_lan import fs
from kobra_lan.config import Config, ProtocolError
from kobra_lan.profiles import (
    Registry,
    ProfileLocalError,
    normalize_darwin_system_alias,
    open_directory,
    validate_name,
)


def _set_private(path, *, is_dir=False):
    fs.set_private_permissions(path, is_dir=is_dir)


def _set_permissive(path, *, is_dir=False):
    if fs.IS_WINDOWS:
        fs._win_set_protected_dacl(path, is_dir=is_dir, extra_sids=('S-1-5-32-545',))
    else:
        path.chmod(0o755 if is_dir else 0o644)


def _create_dir_link(link_path, target_path):
    if fs.IS_WINDOWS:
        result = subprocess.run(
            ['cmd', '/c', 'mklink', '/J', str(link_path), str(target_path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise OSError(result.stderr or result.stdout)
    else:
        link_path.symlink_to(target_path, target_is_directory=True)


def _remove_dir_link(link_path):
    if not (link_path.exists() or os.path.lexists(link_path)):
        return
    if fs.IS_WINDOWS:
        os.rmdir(link_path)
    else:
        link_path.unlink()


def fixture(path, device='Synthetic01'):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _set_private(path.parent, is_dir=True)
    stage = path.parent / ('.pair-' + 'a' * 32)
    stage.mkdir(mode=0o700, exist_ok=True)
    _set_private(stage, is_dir=True)
    for name in ('client.crt', 'client.key'):
        file_path = stage / name
        file_path.write_text('synthetic-' + name, encoding='utf-8')
        _set_private(file_path, is_dir=False)
    cfg = Config('192.0.2.10', 20030, device, 'secret-user', 'secret-password',
                 str(stage / 'client.crt'), str(stage / 'client.key'), 'a' * 64)
    path.write_text(json.dumps(asdict(cfg)), encoding='utf-8')
    _set_private(path, is_dir=False)
    return cfg


def hold_lock(root, ready, release):
    with Registry(root).lock():
        ready.set()
        release.wait(5)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / 'private'
        self.registry = Registry(self.root)

    def add_profile(self, name='bancada'):
        with self.registry.lock():
            path = self.registry.reserve(name)
            cfg = fixture(path)
            self.registry.register(name, '2.0.2.2')
        return cfg

    def test_names_and_read_only_empty(self):
        for name in ('a', 'bancada-2', 'a' * 48):
            self.assertEqual(validate_name(name), name)
        for name in ('', 'A', '../a', '/a', 'a/b', 'a b', 'a\n', 'a' * 49, '2a'):
            self.assertRaises(ProtocolError, validate_name, name)
        self.assertEqual(self.registry.inventory()['profiles'], [])
        self.assertFalse(self.root.exists())

    def test_managed_modes_existing_and_symlinks(self):
        self.add_profile()
        self.assertEqual(self.registry.load('bancada').printer_id, 'Synthetic01')
        for path in (self.root, self.root / 'profiles', self.registry.path('bancada').parent):
            if fs.IS_WINDOWS:
                self.assertTrue(fs.is_dacl_protected(path))
                self.assertTrue(fs._win_is_private_acl(path))
            else:
                self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        index_path = self.root / 'profiles.json'
        if fs.IS_WINDOWS:
            self.assertTrue(fs.is_dacl_protected(index_path))
            self.assertTrue(fs._win_is_private_acl(index_path))
        else:
            self.assertEqual(index_path.stat().st_mode & 0o777, 0o600)
        alias_path = self.root / 'profiles' / 'alias'
        with self.registry.lock():
            self.assertRaises(ProtocolError, self.registry.reserve, 'bancada')
            _create_dir_link(alias_path, self.registry.path('bancada').parent)
            self.addCleanup(_remove_dir_link, alias_path)
            self.assertRaises(ProtocolError, self.registry.reserve, 'alias')
        path = self.registry.path('bancada')
        _set_permissive(path, is_dir=False)
        self.assertRaises(ProfileLocalError, self.registry.load, 'bancada')
        _set_private(path, is_dir=False)
        raw = path.read_bytes()
        path.unlink()
        target = self.root / 'outside'
        target.write_bytes(raw)
        _set_private(target, is_dir=False)
        try:
            path.symlink_to(target)
        except OSError:
            if not fs.IS_WINDOWS:
                raise
        else:
            self.assertRaises(OSError, self.registry.load, 'bancada')

    def test_owned_files_posix_separators_and_case_normalized_explicit_config(self):
        self.add_profile('bancada')
        data = self.registry.read()
        owned = data['profiles']['bancada']['owned_files']
        self.assertIn('config.json', owned)
        for item in owned:
            self.assertNotIn('\\', item)
        self.assertTrue(any(item.endswith('/client.crt') for item in owned))
        self.assertTrue(any(item.endswith('/client.key') for item in owned))

        # On Windows (or simulated Windows case comparison), case-varied managed paths resolve as profiles.
        cfg_path = self.registry.path('bancada')
        if fs.IS_WINDOWS:
            varied = str(cfg_path).upper()
            resolved, source = self.registry.resolve(config=varied)
            self.assertEqual(resolved, cfg_path)
            self.assertEqual(source, {'source': 'profile', 'name': 'bancada'})
        else:
            varied = Path(str(cfg_path).replace('bancada', 'BANCADA').replace('config.json', 'CONFIG.JSON'))
            with patch('kobra_lan.profiles._CASE_INSENSITIVE', True), \
                    patch('kobra_lan.profiles.os.path.normcase', side_effect=str.lower):
                resolved, source = self.registry.resolve(config=varied)
            self.assertEqual(resolved, cfg_path)
            self.assertEqual(source, {'source': 'profile', 'name': 'bancada'})

    def test_unknown_version_and_unsafe_registry(self):
        self.add_profile()
        index = self.root / 'profiles.json'
        original = index.read_bytes()
        for content in ({'version': 2}, {'version': 1, 'profiles': {'../bad': {}}, 'default': None}):
            index.write_text(json.dumps(content), encoding='utf-8')
            self.assertRaises(ProfileLocalError, self.registry.read)
            with self.registry.lock():
                self.assertRaises(ProfileLocalError, self.registry.write, self.registry.empty())
            self.assertEqual(json.loads(index.read_text(encoding='utf-8')), content)
        index.write_bytes(original)
        _set_permissive(index, is_dir=False)
        self.assertRaises(ProfileLocalError, self.registry.read)
        _set_private(index, is_dir=False)
        index.unlink()
        try:
            index.symlink_to(self.registry.path('bancada'))
        except OSError:
            if not fs.IS_WINDOWS:
                raise
        else:
            self.assertRaises(OSError, self.registry.read)

    def test_default_states_and_failures(self):
        self.add_profile()
        self.assertIsNone(self.registry.read()['default'])
        self.registry.select('bancada')
        self.assertEqual(self.registry.resolve()[1]['name'], 'bancada')
        self.assertEqual(self.registry.resolve(config=(self.root / 'explicit.json'))[0], (self.root / 'explicit.json'))
        self.assertRaises(ProtocolError, self.registry.resolve, (self.root / 'explicit.json'), 'bancada')
        self.assertRaises(ProtocolError, self.registry.resolve, name='unknown')
        self.registry.path('bancada').unlink()
        self.assertRaises(OSError, self.registry.select, 'bancada')
        self.assertEqual(self.registry.read()['default'], {'name': 'bancada'})
        with self.registry.lock():
            data = self.registry.read()
            data['default'] = None
            self.registry.write(data)
        self.assertRaises(ProtocolError, self.registry.resolve)

    def test_atomic_failures_never_replace_config(self):
        self.add_profile()
        before = self.registry.path('bancada').read_bytes()
        old = self.registry.read()
        new = {**old, 'default': {'name': 'bancada'}}
        for target in ('kobra_lan.fs.replace_entry', 'kobra_lan.fs.os.fsync'):
            with self.registry.lock(), patch(target, side_effect=OSError('secret')):
                self.assertRaises(OSError, self.registry.write, new)
            self.assertEqual(self.registry.read(), old)
        with self.registry.lock(), patch('kobra_lan.fs.sync_directory', side_effect=OSError('injected after commit')):
            self.assertRaises(OSError, self.registry.write, new)
        self.assertEqual(self.registry.read(), new)
        self.assertEqual(self.registry.path('bancada').read_bytes(), before)
        self.assertEqual(list(self.root.glob('.profiles-*')), [])

    def test_bounded_concurrent_writers_and_shared_leases(self):
        self.add_profile()
        ready, release = multiprocessing.Event(), multiprocessing.Event()
        process = multiprocessing.Process(target=hold_lock, args=(self.root, ready, release))
        process.start()
        try:
            self.assertTrue(ready.wait(5))
            with self.assertRaisesRegex(ProfileLocalError, 'busy'):
                with self.registry.lock(timeout=0.03):
                    pass
        finally:
            release.set()
            process.join(5)
        with self.registry.access(name='bancada'):
            with self.assertRaisesRegex(ProfileLocalError, 'busy'):
                with self.registry.lock(timeout=0.03):
                    pass
        with self.registry.lock(timeout=0):
            pass

    def test_unavailable_inventory_and_no_secrets(self):
        self.add_profile('bancada')
        self.add_profile('oficina')
        self.registry.path('bancada').unlink()
        inventory = self.registry.inventory()
        self.assertEqual([p['available'] for p in inventory['profiles']], [False, True])
        self.assertNotIn('secret-', json.dumps(inventory))
        self.assertNotIn('client.key', json.dumps(inventory))

    @unittest.skipIf(fs.IS_WINDOWS, 'POSIX/Darwin root alias test')
    def test_darwin_system_root_alias_normalization_and_symlink_refusal(self):
        root_symlink = SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_uid=0)
        user_symlink = SimpleNamespace(st_mode=stat.S_IFLNK | 0o777, st_uid=501)
        root_dir = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)

        with patch('kobra_lan.fs.sys.platform', 'linux'), \
                patch('kobra_lan.fs.os.lstat', return_value=root_symlink), \
                patch('kobra_lan.fs.os.readlink', return_value='private/var'):
            self.assertEqual(normalize_darwin_system_alias('/var/folders/test'), Path('/var/folders/test'))
            self.assertEqual(normalize_darwin_system_alias('/tmp/work'), Path('/tmp/work'))

        with patch('kobra_lan.fs.sys.platform', 'darwin'):
            for alias, target in (('var', 'private/var'), ('var', '/private/var'),
                                  ('tmp', 'private/tmp'), ('tmp', '/private/tmp')):
                with patch('kobra_lan.fs.os.lstat', return_value=root_symlink), \
                        patch('kobra_lan.fs.os.readlink', return_value=target):
                    self.assertEqual(normalize_darwin_system_alias(f'/{alias}'), Path(f'/private/{alias}'))
                    self.assertEqual(
                        normalize_darwin_system_alias(f'/{alias}/folders/sub'),
                        Path(f'/private/{alias}/folders/sub'),
                    )
                    self.assertEqual(normalize_darwin_system_alias(f'/{alias}2/sub'), Path(f'/{alias}2/sub'))
                    self.assertEqual(normalize_darwin_system_alias(f'/Users/a/{alias}/sub'), Path(f'/Users/a/{alias}/sub'))
                    self.assertEqual(normalize_darwin_system_alias(f'/private/{alias}/sub'), Path(f'/private/{alias}/sub'))

            with patch('kobra_lan.fs.os.lstat', return_value=user_symlink), \
                    patch('kobra_lan.fs.os.readlink', return_value='private/var'):
                self.assertEqual(normalize_darwin_system_alias('/var/folders/test'), Path('/var/folders/test'))

            for bad_target in ('private/other', '/Users/evil', '../private/var', 'private/tmp'):
                with patch('kobra_lan.fs.os.lstat', return_value=root_symlink), \
                        patch('kobra_lan.fs.os.readlink', return_value=bad_target):
                    self.assertEqual(normalize_darwin_system_alias('/var/folders/test'), Path('/var/folders/test'))

            with patch('kobra_lan.fs.os.lstat', return_value=root_dir):
                self.assertEqual(normalize_darwin_system_alias('/var/folders/test'), Path('/var/folders/test'))

            with patch('kobra_lan.fs.os.lstat', side_effect=OSError('missing')):
                self.assertEqual(normalize_darwin_system_alias('/var/folders/test'), Path('/var/folders/test'))

            # Verify open_directory traverses /private/var/... for verified aliases and rejects descendant symlinks.
            opened = []
            def fake_open(component, flags, dir_fd=None):
                opened.append((component, flags, dir_fd))
                return 100 + len(opened)

            with patch('kobra_lan.fs.os.lstat', return_value=root_symlink), \
                    patch('kobra_lan.fs.os.readlink', return_value='private/var'), \
                    patch('kobra_lan.fs.os.open', side_effect=fake_open), \
                    patch('kobra_lan.fs.os.close'):
                handle = open_directory('/var/folders/work', require_private=False)
                self.assertEqual(handle.fileno(), 100 + len(opened))
                handle.close()
            self.assertEqual([c for c, _, _ in opened], ['/', 'private', 'var', 'folders', 'work'])

            # User-controlled symlink below root stays rejected under darwin too.
            self.root.mkdir(mode=0o700)
            target = self.root / 'real'
            target.mkdir(mode=0o700)
            link = self.root / 'alias'
            link.symlink_to(target)
            with self.assertRaises(OSError):
                open_directory(link)


class CLITests(StorageTests):
    def invoke(self, *args):
        from kobra_lan.cli import main
        stdout = io.StringIO()
        with patch('kobra_lan.cli.Registry', return_value=self.registry), redirect_stdout(stdout), \
                patch('socket.create_connection', side_effect=AssertionError('network forbidden')):
            code = main(["--json", *args])
        return code, json.loads(stdout.getvalue())

    def test_local_commands_and_selector_conflicts(self):
        self.add_profile()
        self.assertEqual(self.invoke('printer', 'list')[0], 0)
        self.assertEqual(self.invoke('printer', 'info', 'bancada')[1]['result']['host'], '192.0.2.10')
        self.assertEqual(self.invoke('printer', 'use', 'bancada')[0], 0)
        self.assertEqual(self.invoke('printer', 'info')[1]['result']['name'], 'bancada')
        for args in (('--printer', 'bancada', '--config', 'unused', 'status'),
                     ('--printer', 'bancada', 'printer', 'info', 'bancada'),
                     ('--config', 'unused', 'printer', 'list'),
                     ('--printer', 'bancada', 'printer', 'use', 'bancada')):
            self.assertEqual(self.invoke(*args)[0], 2)
        self.assertEqual(self.invoke('--printer', 'unknown', 'status')[0], 2)
        self.registry.path('bancada').unlink()
        self.assertEqual(self.invoke('--printer', 'bancada', 'status')[0], 3)

    def test_selection_override_and_local_inspection(self):
        from kobra_lan.cli import main
        from test_client import GCODE
        self.add_profile('bancada')
        self.add_profile('oficina')
        other = self.registry.load('oficina')
        other.host = '192.0.2.11'
        path = self.registry.path('oficina')
        path.write_text(json.dumps(asdict(other)), encoding='utf-8')
        fixture((self.root / 'explicit.json'), 'Explicit01')
        self.assertEqual(self.invoke('printer', 'info')[0], 2)
        self.registry.select('bancada')
        self.assertEqual(self.invoke('--printer', 'oficina', 'printer', 'info')[1]['result']['host'], '192.0.2.11')
        self.assertEqual(self.invoke('--config', str((self.root / 'explicit.json')), 'printer', 'info')[1]['result']['printer_id'], 'Explicit01')
        stdout = io.StringIO()
        with patch('kobra_lan.cli.Registry', return_value=self.registry), redirect_stdout(stdout), \
                patch('kobra_lan.cli.snapshot', side_effect=lambda cfg: {'host': cfg.host}):
            self.assertEqual(main(['--json', '--printer', 'oficina', 'status']), 0)
        self.assertEqual(json.loads(stdout.getvalue())['result']['host'], '192.0.2.11')
        self.assertEqual(self.registry.read()['default'], {'name': 'bancada'})
        self.registry.path('bancada').unlink()
        self.assertEqual(self.invoke('status')[0], 3)
        local = self.root / 'input.gcode'
        local.write_bytes(GCODE)
        self.assertEqual(self.invoke('--printer', 'unknown', 'gcode', 'inspect', str(local))[0], 0)
        self.assertEqual(self.invoke('--printer', '../invalid', 'gcode', 'inspect', str(local))[0], 2)

    def test_formats_never_confirm_local_removal(self):
        from kobra_lan.cli import main
        self.add_profile()
        path = self.registry.path('bancada')
        before = (path.read_bytes(), path.stat().st_mode)
        for mode in ([], ['--json']):
            with patch('kobra_lan.cli.Registry', return_value=self.registry), \
                    patch('sys.stdin', io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(main([*mode, 'printer', 'remove', 'bancada']), 2)
            observed = (path.read_bytes(), path.stat().st_mode)
            self.assertEqual(observed, before)
            self.assertIn('bancada', self.registry.read()['profiles'])

    def test_files_routes_share_named_and_explicit_selection(self):
        self.add_profile('bancada')
        fixture((self.root / 'explicit.json'), 'Explicit01')
        for selectors, identity in ((['--printer', 'bancada'], 'Synthetic01'),
                                    (['--config', str((self.root / 'explicit.json'))], 'Explicit01')):
            with patch('kobra_lan.cli.MQTT') as mqtt, \
                    patch('kobra_lan.cli.list_files', return_value=[]), \
                    patch('kobra_lan.cli.file_details', return_value={'filename': 'test.gcode'}):
                self.assertEqual(self.invoke(*selectors, 'files', 'list')[0], 0)
                self.assertEqual(mqtt.call_args.args[0].printer_id, identity)
                self.assertEqual(self.invoke(*selectors, 'files', 'info', 'test.gcode')[0], 0)
                self.assertEqual(mqtt.call_args.args[0].printer_id, identity)
        self.registry.select('bancada')
        with patch('kobra_lan.cli.MQTT') as mqtt, patch('kobra_lan.cli.list_files', return_value=[]):
            self.assertEqual(self.invoke('files', 'list')[0], 0)
            self.assertEqual(mqtt.call_args.args[0].printer_id, 'Synthetic01')

    def test_named_pairing_real_publication_and_default(self):
        bundle = SimpleNamespace(model_id=20030, device_id='Synthetic01', username='secret-user',
                                 password='secret-password', certificate='synthetic cert', private_key='synthetic key')
        with patch('kobra_lan.pairing.provision', return_value=bundle), \
                patch('kobra_lan.pairing.observe_fingerprint', return_value='a' * 64), \
                patch('kobra_lan.pairing.verify_status', return_value={'firmware': '2.0.2.2', 'state': 'printing'}):
            code, report = self.invoke('printer', 'pair', '--name', 'bancada', '--host', '192.0.2.10', '--trust-sha256', 'a' * 64)
            self.assertEqual(code, 0)
            self.assertFalse(report['result']['default'])
            self.assertIsNone(self.registry.read()['default'])
            self.assertEqual(self.invoke('printer', 'pair', '--name', 'oficina', '--host', '192.0.2.10', '--trust-sha256', 'a' * 64, '--default')[0], 0)
        self.assertEqual(self.registry.read()['default'], {'name': 'oficina'})
        self.assertEqual(self.registry.load('bancada').printer_id, self.registry.load('oficina').printer_id)
        for args in (('printer', 'pair', '--name', '../bad', '--host', '192.0.2.10'),
                     ('printer', 'pair', '--name', 'bancada', '--host', '192.0.2.10'),
                     ('printer', 'pair', '--default', '--host', '192.0.2.10'),
                     ('--config', 'unused', 'printer', 'pair', '--name', 'third', '--host', '192.0.2.10'),
                     ('--printer', 'bancada', 'printer', 'pair', '--host', '192.0.2.10')):
            with patch('kobra_lan.pairing.provision') as provision:
                self.assertEqual(self.invoke(*args)[0], 2)
                provision.assert_not_called()
        self.assertEqual(self.invoke('printer', 'pair', '--name', 'untrusted', '--host', '192.0.2.10', '--trust-sha256', 'invalid')[0], 2)

    def test_partial_named_publication_and_default_reconciliation(self):
        def publish(path, host, expected):
            fixture(path)
            return {'firmware': '2.0.2.2'}
        # Before config publication: no entry or selected default.
        with patch('kobra_lan.pairing.pair', side_effect=OSError('secret failure')):
            self.assertRaises(OSError, self.registry.pair, 'before', '192.0.2.10', 'a' * 64)
        self.assertEqual(self.registry.read()['profiles'], {})
        # After config publication, before registry commit: orphan remains intact.
        with patch('kobra_lan.pairing.pair', side_effect=publish), patch.object(self.registry, 'write', side_effect=OSError('secret')):
            self.assertRaisesRegex(ProfileLocalError, 'unregistered', self.registry.pair, 'orphan', '192.0.2.10', 'a' * 64)
        self.assertEqual(Config.load(self.registry.path('orphan')).mqtt_password, 'secret-password')
        code, report = self.invoke('--config', str(self.registry.path('orphan')), 'printer', 'info')
        self.assertEqual(code, 0)
        self.assertEqual(report['result']['source'], 'explicit-config')
        self.assertEqual(report['result']['printer_id'], 'Synthetic01')
        self.assertNotIn('orphan', self.registry.read()['profiles'])
        real_write = self.registry.write
        def commit_then_fail(data):
            real_write(data)
            raise OSError('secret')
        with patch('kobra_lan.pairing.pair', side_effect=publish), patch.object(self.registry, 'write', side_effect=commit_then_fail):
            self.assertRaisesRegex(ProfileLocalError, 'registered', self.registry.pair, 'committed', '192.0.2.10', 'a' * 64)
        self.assertEqual(self.registry.load('committed').printer_id, 'Synthetic01')
        calls = 0
        def fail_default(data):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise OSError('secret')
            real_write(data)
        with patch('kobra_lan.pairing.pair', side_effect=publish), patch.object(self.registry, 'write', side_effect=fail_default):
            self.assertRaisesRegex(ProfileLocalError, 'default unchanged', self.registry.pair, 'registered', '192.0.2.10', 'a' * 64, True)
        self.assertIsNone(self.registry.read()['default'])
        self.registry.select('registered')
        self.assertEqual(self.registry.read()['default'], {'name': 'registered'})

    def test_removal_consent_revalidation_and_receipt(self):
        self.add_profile()
        self.registry.select('bancada')
        before = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        for answer, terminal in (('yes\n', False), ('no\n', True), ('', True), ('yes' + ' ' * 32, True)):
            stdin = io.StringIO(answer)
            stdin.isatty = lambda: terminal
            self.assertRaises(ProtocolError, self.registry.remove, 'bancada', False, stdin, io.StringIO())
            self.assertEqual({str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, before)
        stdin = io.StringIO('yes\n')
        stdin.isatty = lambda: True
        stderr = io.StringIO()
        result = self.registry.remove('bancada', stdin=stdin, stderr=stderr)
        self.assertTrue(result['registration_removed'])
        self.assertFalse(result['cleanup_failed'])
        self.assertEqual(len(result['deleted_files']), 3)
        self.assertEqual(result['preserved_files'], [])
        self.assertIn('local_removal_preview', stderr.getvalue())
        self.assertNotIn('secret-', json.dumps(result))
        self.assertIsNone(self.registry.read()['default'])
        self.assertRaises(ProtocolError, self.registry.resolve)
        self.assertFalse(self.registry.path('bancada').parent.exists())
        self.assertEqual(self.invoke('printer', 'remove', 'bancada', '--yes')[0], 2)

    def test_removal_shared_symlink_unknown_and_io_failure(self):
        cfg = self.add_profile()
        self.add_profile('oficina')
        self.registry.select('oficina')
        # Retained profile and other managed references preserve known shared PEMs.
        other = self.registry.load('oficina')
        other.client_cert = cfg.client_cert
        self.registry.path('oficina').write_text(json.dumps(asdict(other)), encoding='utf-8')
        root = self.registry.path('bancada').parent
        (root / 'unknown.txt').write_text('keep', encoding='utf-8')
        key = Path(cfg.client_key)
        key_is_symlink = False
        try:
            key.unlink()
            key.symlink_to('/does-not-exist')
            key_is_symlink = True
        except OSError:
            if not fs.IS_WINDOWS:
                raise
            # Unprivileged Windows accounts cannot create file symlinks; make key non-private instead.
            key.write_text('synthetic-client.key', encoding='utf-8')
            _set_permissive(key, is_dir=False)
        result = self.registry.remove('bancada', yes=True)
        self.assertIn(cfg.client_cert, result['preserved_files'])
        self.assertIn(cfg.client_key, result['preserved_files'])
        self.assertTrue((root / 'unknown.txt').exists())
        if key_is_symlink:
            self.assertTrue(key.is_symlink())
        else:
            self.assertTrue(key.exists())
            _set_private(key, is_dir=False)
        self.assertEqual(self.registry.read()['default'], {'name': 'oficina'})
        self.assertEqual(self.registry.load('oficina').client_cert, cfg.client_cert)
        self.add_profile('failed')
        real_unlink = fs.unlink_entry
        def injected(handle, name):
            if name == 'client.key':
                raise OSError('secret-key')
            return real_unlink(handle, name)
        with patch('kobra_lan.fs.unlink_entry', side_effect=injected):
            result = self.registry.remove('failed', yes=True)
        self.assertTrue(result['cleanup_failed'])
        self.assertNotIn('failed', self.registry.read()['profiles'])
        self.assertTrue(any('client.key' in f for f in result['preserved_files']))

    def test_removal_active_lease_and_metadata_change(self):
        self.add_profile()
        with self.registry.access(config=self.registry.path('bancada')):
            self.assertRaisesRegex(ProfileLocalError, 'busy', self.registry.remove, 'bancada', True)
        self.assertIn('bancada', self.registry.read()['profiles'])
        stdin = io.StringIO('yes\n')
        stdin.isatty = lambda: True
        def confirm(size):
            self.registry.select('bancada')
            return 'yes\n'
        stdin.readline = confirm
        self.assertRaisesRegex(ProtocolError, 'changed', self.registry.remove, 'bancada', False, stdin, io.StringIO())
        self.assertTrue(self.registry.path('bancada').exists())

    def test_same_device_markers_survive_other_name_and_repair(self):
        import hashlib
        from test_client import GCODE
        from test_start import Client, GCODE as START_GCODE
        from kobra_lan.start import attempt_id, build_plan
        from kobra_lan.upload import describe, atomic_json
        cfg = self.add_profile()
        self.add_profile('oficina')
        gcode = self.root / 'input.gcode'
        gcode.write_bytes(GCODE)
        sha = hashlib.sha256(GCODE).hexdigest()
        device_digest = hashlib.sha256(cfg.printer_id.encode()).hexdigest()
        state = self.root / 'custom-state'
        device = device_digest[:16]
        directory = state / device
        directory.mkdir(parents=True, mode=0o700)
        _set_private(directory, is_dir=True)
        attempt_file = directory / (sha + '.attempt')
        attempt_file.write_text('uncertain upload', encoding='utf-8')
        _set_private(attempt_file, is_dir=False)
        args = ['--state-dir', str(state), 'files', 'upload', str(gcode), '--execute', '--sha256', sha]
        self.assertEqual(self.invoke('--printer', 'bancada', *args)[0], 2)
        self.assertEqual(self.invoke('--printer', 'oficina', *args)[0], 2)
        self.registry.remove('bancada', yes=True)
        self.add_profile('bancada')
        self.assertEqual(self.invoke('--printer', 'bancada', *args)[0], 2)
        self.assertEqual(attempt_file.read_text(encoding='utf-8'), 'uncertain upload')
        # A prior uncertain start remains blocked through both names as well.
        gcode.write_bytes(START_GCODE)
        _, manifest = describe(gcode, 'test.gcode')
        atomic_json(directory / (manifest['sha256'] + '.json'), {**manifest, 'status': 'uploaded_verified_by_listing_and_metadata'})
        starts = state / 'starts' / device
        starts.mkdir(parents=True, mode=0o700)
        _set_private(starts, is_dir=True)
        root_id = attempt_id(device_digest, manifest['sha256'], None)
        start_attempt = starts / (root_id + '.attempt')
        start_attempt.write_text('uncertain start', encoding='utf-8')
        _set_private(start_attempt, is_dir=False)
        plan = build_plan(cfg, Client(cfg), gcode, 'test.gcode', {0: 1}, True, False, False)
        args = ['--state-dir', str(state), 'print', 'start', str(gcode), '--name', 'test.gcode', '--slot-map', '0=1',
                '--auto-leveling', 'on', '--vibration-compensation', 'off', '--flow-calibration', 'off',
                '--execute', '--plan-sha256', plan['plan_sha256']]
        tracked = [self.registry.path('bancada'), self.registry.path('oficina'),
                   directory / (manifest['sha256'] + '.json'), attempt_file,
                   start_attempt]
        baseline = [(p.read_bytes(), p.stat().st_mode) for p in tracked]
        with patch('kobra_lan.start.MQTT', Client):
            for name in ('bancada', 'oficina'):
                code, result = self.invoke('--printer', name, *args)
                self.assertEqual(code, 2, result)
                self.assertEqual(result['error']['code'], 'validation_failed')
                self.assertIn('Start already attempted', result['error']['message'])
        with patch.object(self.registry, 'access') as access:
            code, result = self.invoke('--printer', 'oficina', *args, '--slot-map', '0=2')
            self.assertEqual(code, 2)
            self.assertEqual(result['error']['code'], 'invalid_arguments')
            access.assert_not_called()
        self.assertEqual(start_attempt.read_text(encoding='utf-8'), 'uncertain start')
        self.assertEqual([(p.read_bytes(), p.stat().st_mode) for p in tracked], baseline)
        self.assertEqual(Client.starts, 0)

    def test_removal_commit_failure_reports_retained_files_and_actual_state(self):
        self.add_profile()
        self.registry.select('bancada')
        real_write = self.registry.write
        def after_commit(data):
            real_write(data)
            raise OSError('injected fsync after commit')
        with patch.object(self.registry, 'write', side_effect=after_commit):
            code, report = self.invoke('printer', 'remove', 'bancada', '--yes')
        self.assertEqual(code, 3)
        self.assertTrue(report['result']['registration_removed'])
        self.assertEqual(report['result']['deleted_files'], [])
        self.assertTrue(self.registry.path('bancada').exists())
        self.assertIsNone(self.registry.read()['default'])

    def test_write_failure_and_managed_parent_permissions(self):
        self.add_profile()
        before = self.registry.read()
        with self.registry.lock(), patch('kobra_lan.fs.json.dump', side_effect=OSError('injected write')):
            self.assertRaises(OSError, self.registry.write, {**before, 'default': {'name': 'bancada'}})
        self.assertEqual(self.registry.read(), before)
        self.assertEqual(list(self.root.glob('.profiles-*')), [])
        profiles_dir = self.root / 'profiles'
        _set_permissive(profiles_dir, is_dir=True)
        self.addCleanup(_set_private, profiles_dir, is_dir=True)
        self.assertRaises(ProfileLocalError, self.registry.load, 'bancada')

    def test_damaged_config_types_do_not_hide_healthy_entries(self):
        self.add_profile('bancada')
        self.add_profile('oficina')
        path = self.registry.path('bancada')
        raw = json.loads(path.read_text(encoding='utf-8'))
        for change in ({'printer_id': 42}, {'mqtt_password': []}, {'mqtt_port': float('inf')}, {'http_port': 0}):
            path.write_text(json.dumps({**raw, **change}), encoding='utf-8')
            code, report = self.invoke('printer', 'list')
            self.assertEqual(code, 0)
            self.assertEqual([p['available'] for p in report['result']['profiles']], [False, True])

    def test_cleanup_revalidates_name_and_entire_manifest_before_any_deletion(self):
        self.add_profile()
        entry = self.registry.read()['profiles']['bancada']
        original = {str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        with patch('kobra_lan.profiles.open_directory', side_effect=AssertionError('must reject before filesystem access')):
            for name in ('../outside', '/outside', 'bancada/../../outside', '..', '', 'Bancada'):
                self.assertRaises(ProtocolError, self.registry._cleanup, name, entry, set(), False)
            for filename in ('../outside', '/outside', '.pair-' + 'a' * 32 + '/../../outside'):
                invalid = {**entry, 'owned_files': ['config.json', filename]}
                self.assertRaises(ProtocolError, self.registry._cleanup, 'bancada', invalid, set(), False)
        self.assertEqual({str(p): p.read_bytes() for p in self.root.rglob('*') if p.is_file()}, original)

    def test_symlinked_managed_root_is_rejected(self):
        actual = Path(self.temporary.name) / 'actual'
        fixture(actual / 'config.json')
        _create_dir_link(self.root, actual)
        self.addCleanup(_remove_dir_link, self.root)
        self.assertEqual(self.invoke('printer', 'info')[0], 3)
        self.assertEqual(self.invoke('printer', 'list')[0], 3)
        self.assertEqual(self.invoke('--config', str(actual / 'config.json'), 'printer', 'info')[0], 3)
        self.assertFalse((actual / '.profiles.lock').exists())
        self.assertFalse((actual / 'profiles.json').exists())

    def test_first_adoption_acquires_a_lease_before_loading_a_managed_selection(self):
        original_resolve = self.registry.resolve
        def adopt(config=None, name=None):
            self.add_profile()
            self.registry.select('bancada')
            return original_resolve(config, name)
        with patch.object(self.registry, 'resolve', side_effect=adopt):
            with self.registry.access() as (cfg, source):
                self.assertEqual(source['name'], 'bancada')
                with self.assertRaisesRegex(ProfileLocalError, 'busy'):
                    with self.registry.lock(timeout=0):
                        pass

    def test_experimental_readonly_profile_persistence_and_legacy_compatibility(self):
        # 1. Legacy Kobra X profile omitting qualification_tier in both config.json and profiles.json.
        self.add_profile('legacy')
        legacy_cfg_path = self.registry.path('legacy')
        legacy_cfg = json.loads(legacy_cfg_path.read_text(encoding='utf-8'))
        legacy_cfg.pop('qualification_tier', None)
        legacy_cfg_path.write_text(json.dumps(legacy_cfg), encoding='utf-8')
        _set_private(legacy_cfg_path, is_dir=False)
        index_path = self.root / 'profiles.json'
        index = json.loads(index_path.read_text(encoding='utf-8'))
        index['profiles']['legacy'].pop('qualification_tier', None)
        index_path.write_text(json.dumps(index), encoding='utf-8')
        _set_private(index_path, is_dir=False)

        code, info_legacy = self.invoke('printer', 'info', 'legacy')
        self.assertEqual(code, 0, info_legacy)
        self.assertEqual(info_legacy['result']['qualification_tier'], 'qualified')

        # 2. Pair an experimental_readonly Kobra S1 via CLI --experimental-model and inspect offline.
        def fake_pair(destination, host, expected=None, *, experimental_model=False):
            self.assertTrue(experimental_model)
            path = Path(destination)
            stage = path.parent / ('.pair-' + 'b' * 32)
            stage.mkdir(mode=0o700, exist_ok=True)
            _set_private(stage, is_dir=True)
            for fname in ('client.crt', 'client.key'):
                fp = stage / fname
                fp.write_text('synthetic-' + fname, encoding='utf-8')
                _set_private(fp, is_dir=False)
            cfg = Config(
                host, 20025, 'SyntheticS1', 'user', 'pass',
                str(stage / 'client.crt'), str(stage / 'client.key'), 'b' * 64,
                qualification_tier='experimental_readonly',
            )
            path.write_text(json.dumps(asdict(cfg)), encoding='utf-8')
            _set_private(path, is_dir=False)
            return {
                'config_path': str(path),
                'model_id': 20025,
                'qualification_tier': 'experimental_readonly',
                'firmware': '2.5.3.1',
                'state': 'free',
                'tls_sha256': 'b' * 64,
            }

        with patch('kobra_lan.pairing.pair', side_effect=fake_pair):
            code, paired = self.invoke(
                'printer', 'pair', '--name', 'kobra-s1', '--host', '192.0.2.25',
                '--trust-sha256', 'b' * 64, '--experimental-model', '--default',
            )
        self.assertEqual(code, 0, paired)
        self.assertEqual(paired['result']['qualification_tier'], 'experimental_readonly')
        self.assertTrue(paired['result']['default'])

        saved_index = json.loads(index_path.read_text(encoding='utf-8'))
        self.assertEqual(
            saved_index['profiles']['kobra-s1']['qualification_tier'],
            'experimental_readonly',
        )

        # Offline printer list, printer info, and printer use expose qualification_tier cleanly.
        code, listed = self.invoke('printer', 'list')
        self.assertEqual(code, 0, listed)
        by_name = {entry['name']: entry for entry in listed['result']['profiles']}
        self.assertEqual(by_name['legacy']['qualification_tier'], 'qualified')
        self.assertEqual(by_name['kobra-s1']['qualification_tier'], 'experimental_readonly')

        code, info_s1 = self.invoke('printer', 'info')
        self.assertEqual(code, 0, info_s1)
        self.assertEqual(info_s1['result']['name'], 'kobra-s1')
        self.assertEqual(info_s1['result']['qualification_tier'], 'experimental_readonly')
        self.assertEqual(info_s1['result']['last_observed_firmware'], '2.5.3.1')

        code, used = self.invoke('printer', 'use', 'legacy')
        self.assertEqual(code, 0, used)
        code, used_s1 = self.invoke('printer', 'use', 'kobra-s1')
        self.assertEqual(code, 0, used_s1)

        # Mismatched qualification_tier between profiles.json and config.json is rejected on load.
        saved_index['profiles']['kobra-s1']['qualification_tier'] = 'qualified'
        saved_index['profiles']['kobra-s1']['firmware'] = '2.0.2.2'
        index_path.write_text(json.dumps(saved_index), encoding='utf-8')
        _set_private(index_path, is_dir=False)
        self.assertRaises(ProtocolError, self.registry.load, 'kobra-s1')

    def test_explicit_orphan_recovery_rejects_linked_managed_profile_dir_but_allows_outside_orphan(self):
        outside = self.root / 'outside-orphan'
        outside_cfg = outside / 'config.json'
        fixture(outside_cfg)
        profiles_dir = self.registry.root / 'profiles'
        profiles_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
        _set_private(self.registry.root, is_dir=True)
        _set_private(profiles_dir, is_dir=True)
        linked_orphan_dir = profiles_dir / 'bench'
        _create_dir_link(linked_orphan_dir, outside)
        self.addCleanup(_remove_dir_link, linked_orphan_dir)

        code, rejected = self.invoke('--config', str(linked_orphan_dir / 'config.json'), 'printer', 'info')
        self.assertEqual(code, 3, rejected)
        self.assertFalse(rejected['ok'])

        code, recovered = self.invoke('--config', str(outside_cfg), 'printer', 'info')
        self.assertEqual(code, 0, recovered)
        self.assertEqual(recovered['result']['source'], 'explicit-config')
        self.assertEqual(recovered['result']['printer_id'], 'Synthetic01')
