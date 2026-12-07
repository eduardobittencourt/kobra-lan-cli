"""Private local profile registry; no device access or operational state writes."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import sys
import uuid

from . import fs
from .config import Config, ProtocolError
from .fs import (
    DARWIN_SYSTEM_ROOT_ALIASES,
    DIRECTORY_FLAGS,
    normalize_darwin_system_alias,
)
from .qualification import (
    QUALIFICATION_TIER_QUALIFIED,
    is_qualified_profile_firmware,
    is_valid_qualification_tier,
)

CONFIG_FILE = 'config.json'
REGISTRY_FILE = 'profiles.json'
UNKNOWN_PROFILE = 'Unknown profile; run printer list'

__all__ = [
    'CONFIG_FILE',
    'DARWIN_SYSTEM_ROOT_ALIASES',
    'DIRECTORY_FLAGS',
    'ProfileLocalError',
    'ProfileSelectionError',
    'REGISTRY_FILE',
    'Registry',
    'UNKNOWN_PROFILE',
    'normalize_darwin_system_alias',
    'open_directory',
    'private',
    'read_json',
    'validate_name',
]


class ProfileSelectionError(ProtocolError):
    """A missing or conflicting explicit selection, rather than broken local access."""


class ProfileLocalError(OSError):
    """Safe local diagnostics, independent of arbitrary filesystem contents."""
    def __init__(self, message, result=None):
        super().__init__(message)
        self.result = result


def validate_name(name):
    if not isinstance(name, str) or re.fullmatch(r'[a-z][a-z0-9-]{0,47}', name) is None:
        raise ProtocolError('Profile name must match [a-z][a-z0-9-]{0,47}')
    return name


def private(handle_or_fd, directory=False):
    if directory:
        fs.check_private_dir(handle_or_fd, error_cls=ProfileLocalError)
    else:
        fs.check_private_file(handle_or_fd, error_cls=ProfileLocalError)


def open_directory(path, create=False, require_private=True):
    """Walk every component without following symlinks or NTFS reparse points."""
    return fs.open_directory(path, create=create, require_private=require_private, error_cls=ProfileLocalError)


def read_json(handle, name):
    return fs.read_json_file(handle, name, error_cls=ProfileLocalError)


_CASE_INSENSITIVE = fs.IS_WINDOWS


def _relative_parts_under(path, candidate):
    """Return relative parts of path under candidate, case-normalized on Windows."""
    if _CASE_INSENSITIVE:
        norm_path = Path(os.path.normcase(os.path.abspath(str(path))))
        norm_candidate = Path(os.path.normcase(os.path.abspath(str(candidate))))
        if not norm_path.is_relative_to(norm_candidate):
            return None
        return norm_path.relative_to(norm_candidate).parts
    if not path.is_relative_to(candidate):
        return None
    return path.relative_to(candidate).parts


def _owned_rel_path(root, relative):
    return root / Path(*relative.split('/'))


def _norm_ref(path_str):
    return os.path.normcase(path_str) if _CASE_INSENSITIVE else path_str


class Registry:
    def __init__(self, root=None):
        self.root = Path(os.path.abspath(root or Path.home() / '.config/kobra-lan'))

    def path(self, name):
        return self.root / 'profiles' / validate_name(name) / CONFIG_FILE

    def empty(self):
        return {'version': 1, 'default': None, 'profiles': {}}

    def _validate_entry(self, name, entry):
        validate_name(name)
        required_keys = {'config_path', 'owned_files', 'firmware'}
        allowed_keys = required_keys | {'qualification_tier'}
        if (not isinstance(entry, dict) or not (required_keys <= set(entry) <= allowed_keys)
                or entry.get('config_path') != str(self.path(name))
                or not isinstance(entry.get('owned_files'), list)):
            raise ValueError
        for relative in entry['owned_files']:
            if not isinstance(relative, str) or not self._owned_name(relative):
                raise ValueError
        tier = entry.get('qualification_tier', QUALIFICATION_TIER_QUALIFIED)
        if not is_valid_qualification_tier(tier):
            raise ValueError
        if not is_qualified_profile_firmware(entry.get('firmware'), tier=tier):
            raise ValueError

    def _validate_index(self, data):
        if (not isinstance(data, dict) or type(data.get('version')) is not int or data['version'] != 1
                or not isinstance(data.get('profiles'), dict)):
            raise ValueError
        for name, entry in data['profiles'].items():
            self._validate_entry(name, entry)
        selected = data.get('default')
        if selected is not None:
            if not isinstance(selected, dict) or set(selected) != {'name'} or selected['name'] not in data['profiles']:
                raise ValueError
        return data

    def read(self):
        try:
            handle = open_directory(self.root, require_private=False)
        except FileNotFoundError:
            return self.empty()
        try:
            try:
                data = read_json(handle, REGISTRY_FILE)
            except FileNotFoundError:
                return self.empty()
            private(handle, directory=True)
            return self._validate_index(data)
        except (ValueError, TypeError, KeyError, ProtocolError):
            raise ProfileLocalError('Profile registry is invalid or has an unknown version; preserve it for local review') from None
        finally:
            handle.close()

    @staticmethod
    def _owned_name(relative):
        return relative == CONFIG_FILE or re.fullmatch(r'\.pair-[0-9a-f]{32}/(client\.crt|client\.key|candidate\.json)', relative) is not None

    @contextmanager
    def lock(self, exclusive=True, create=True, timeout=1.0):
        """Readers do not create metadata; a missing lock means a pristine registry."""
        try:
            handle = open_directory(self.root, create=create, require_private=create)
        except FileNotFoundError:
            yield False
            return
        try:
            lock_ctx = fs.acquire_file_lock(
                handle,
                '.profiles.lock',
                exclusive=exclusive,
                create=create,
                timeout=timeout,
                require_private=True,
                error_cls=ProfileLocalError,
                busy_error=ProfileLocalError('Profile storage is busy; wait for the active operation to finish'),
            )
            try:
                lock_fd = lock_ctx.__enter__()
            except FileNotFoundError:
                # Every managed writer creates this file before publishing its index.
                if (self.root / REGISTRY_FILE).exists():
                    raise ProfileLocalError('Managed registry lock is missing; preserve storage for local review') from None
                yield False
                return
            try:
                private(handle, directory=True)
                yield True
            except BaseException as exc:
                if not lock_ctx.__exit__(type(exc), exc, exc.__traceback__):
                    raise
            else:
                lock_ctx.__exit__(None, None, None)
            del lock_fd
        finally:
            handle.close()

    def write(self, data):
        """Caller holds exclusive lock; after replace, errors retain the committed index."""
        with open_directory(self.root) as handle:
            fs.atomic_write_json(
                handle,
                REGISTRY_FILE,
                data,
                ensure_ascii=True,
                temp_name='.profiles-' + uuid.uuid4().hex,
                before_replace=self.read,
            )

    def reserve(self, name):
        name = validate_name(name)
        if name in self.read()['profiles']:
            raise ProtocolError('Profile already registered; choose a new name')
        with open_directory(self.root / 'profiles', create=True) as handle:
            try:
                fs.mkdir_entry(handle, name, private=True)
            except FileExistsError:
                raise ProtocolError('Profile destination exists; inspect locally instead of repeating provisioning') from None
            fs.sync_directory(handle)
        return self.path(name)

    def load(self, name, data=None):
        name = validate_name(name)
        data = self.read() if data is None else data
        if name not in data['profiles']:
            raise ProfileSelectionError(UNKNOWN_PROFILE)
        path = self.path(name)
        open_directory(self.root / 'profiles').close()
        with open_directory(path.parent) as handle:
            raw = read_json(handle, path.name)
            cfg = Config(**raw)
            # Validate known files via no-follow descriptors, including PEM paths.
            for filename in (cfg.client_cert, cfg.client_key):
                with open_directory(Path(filename).parent) as parent:
                    secret = fs.open_file_read(
                        parent, Path(filename).name, require_private=True, error_cls=ProfileLocalError
                    )
                    os.close(secret)
            # Existing config schema and validation remain authoritative.
            cfg.validate()
            entry = data['profiles'][name]
            if isinstance(entry, dict) and ('config_path' in entry or 'qualification_tier' in entry):
                expected_tier = entry.get('qualification_tier', QUALIFICATION_TIER_QUALIFIED)
                if cfg.qualification_tier != expected_tier:
                    raise ProtocolError('Profile qualification_tier does not match saved configuration')
            return cfg

    def register(self, name, firmware):
        cfg = self.load_unregistered(name)
        parent = self.path(name).parent
        owned = [CONFIG_FILE]
        for filename in (cfg.client_cert, cfg.client_key):
            relative = Path(filename).relative_to(parent).as_posix()
            if not self._owned_name(relative):
                raise ProfileLocalError('Unrecognized managed pairing material; inspect the complete config locally')
            owned.append(relative)
        # Interrupted pairing finalization can retain this extra hardlink.
        candidate_path = Path(cfg.client_key).parent.relative_to(parent) / 'candidate.json'
        if (parent / candidate_path).exists():
            owned.append(candidate_path.as_posix())
        data = self.read()
        if name in data['profiles']:
            raise ProtocolError('Profile already registered')
        data['profiles'][name] = {
            'config_path': str(self.path(name)),
            'firmware': firmware,
            'owned_files': owned,
            'qualification_tier': cfg.qualification_tier,
        }
        self.write(data)

    def load_unregistered(self, name):
        return self.load(name, {'profiles': {name: {}}})

    def select(self, name):
        with self.lock():
            self.load(name)
            data = self.read()
            data['default'] = {'name': name}
            self.write(data)
        return {'name': name, 'default': True}

    def _explicit(self, config):
        path = Path(os.path.abspath(config))
        normalized = normalize_darwin_system_alias(path)
        for candidate in (self.root / 'profiles', (self.root / 'profiles').resolve()):
            relative = None
            for target in (path, normalized):
                relative = _relative_parts_under(target, candidate)
                if relative is not None:
                    break
            if relative is None:
                continue
            if len(relative) != 2 or relative[1] != CONFIG_FILE:
                raise ProtocolError('Explicit managed configuration must name a complete profile config')
            name = validate_name(relative[0])
            if name in self.read()['profiles']:
                self.load(name)
                return self.path(name), {'source': 'profile', 'name': name}
            # A published orphan is recoverable via explicit config, never via --printer,
            # but still must reside in real private managed directories without links.
            self.load_unregistered(name)
            return self.path(name), {'source': 'explicit-config', 'name': None}
        return path, {'source': 'explicit-config', 'name': None}

    def resolve(self, config=None, name=None):
        if config is not None and name is not None:
            raise ProtocolError('--config and --printer are mutually exclusive')
        if name is not None:
            validate_name(name)
        if config is not None:
            return self._explicit(config)
        data = self.read()
        if name is None:
            selected = data['default']
            if selected is None:
                raise ProfileSelectionError('No default selected; run printer use NAME or supply --printer/--config')
            name = selected['name']
        if name not in data['profiles']:
            raise ProfileSelectionError(UNKNOWN_PROFILE)
        return self.path(name), {'source': 'profile', 'name': name}

    @contextmanager
    def access(self, config=None, name=None):
        # Lock before resolution so selection/removal cannot race config loading.
        with self.lock(exclusive=False, create=False) as leased:
            path, source = self.resolve(config, name)
            if source['source'] == 'profile' and not leased:
                # A writer published profiles after the missing-lock check; acquire its lock.
                with self.lock(exclusive=False, create=False):
                    yield self.load(source['name']), {**source, 'config_path': str(path)}
            else:
                cfg = self.load(source['name']) if source['source'] == 'profile' else Config.load(path)
                yield cfg, {**source, 'config_path': str(path)}

    def metadata(self, cfg, path, source, data):
        name = source.get('name')
        return {**source, 'config_path': str(path), 'available': True, 'host': cfg.host,
                'model_id': cfg.type_id, 'printer_id': cfg.printer_id, 'tls_sha256': cfg.tls_sha256,
                'qualification_tier': cfg.qualification_tier,
                'default': name is not None and data['default'] == {'name': name},
                'last_observed_firmware': data['profiles'].get(name, {}).get('firmware')}

    def info(self, config=None, name=None):
        with self.access(config, name) as (cfg, source):
            return self.metadata(cfg, source['config_path'], source, self.read())

    def inventory(self):
        with self.lock(exclusive=False, create=False):
            data = self.read()
            entries = []
            for name in data['profiles']:
                source = {'source': 'profile', 'name': name}
                try:
                    entry = self.metadata(self.load(name, data), self.path(name), source, data)
                except (OSError, ValueError, TypeError, KeyError, ProtocolError):
                    entry = {**source, 'available': False, 'default': data['default'] == {'name': name},
                             'code': 'local_config_unavailable'}
                entries.append(entry)
            return {'profiles': entries, 'default': data['default']}

    def _observed_registration(self, name):
        try:
            return name in self.read()['profiles']
        except (OSError, ValueError, TypeError, KeyError, ProtocolError):
            return None

    def _observed_default(self, name):
        try:
            return self.read()['default'] == {'name': name}
        except (OSError, ValueError, TypeError, KeyError, ProtocolError):
            return None

    @staticmethod
    def _outcome(value, yes, no, unknown='uncertain'):
        if value is None:
            return unknown
        return yes if value else no

    def _register_published(self, name, destination, firmware):
        try:
            self.register(name, firmware)
        except (OSError, ValueError, TypeError, KeyError, ProtocolError):
            registered = self._observed_registration(name)
            outcome = self._outcome(registered, 'registered', 'unregistered', 'registration uncertain')
            result = {'name': name, 'config_path': str(destination), 'registered': registered,
                      'default': self._observed_default(name)}
            raise ProfileLocalError(f'Named config committed; profile {name} {outcome}. Retain PEMs; inspect printer list and complete config locally, do not repeat provisioning', result) from None

    def _select_published(self, name, destination):
        data = self.read()
        data['default'] = {'name': name}
        try:
            self.write(data)
        except (OSError, ValueError, TypeError, KeyError, ProtocolError):
            selected = self._observed_default(name)
            outcome = self._outcome(selected, 'selected', 'unchanged')
            result = {'name': name, 'config_path': str(destination), 'registered': True, 'default': selected}
            raise ProfileLocalError(f'Profile {name} committed; default {outcome}. Retain PEMs, inspect printer list and run printer use {name} locally; do not repeat provisioning', result) from None

    def pair(self, name, host, expected=None, make_default=False, *, experimental_model=False):
        """Reserve before provisioning; reconcile ambiguous commits without replay."""
        from .pairing import pair, validate_host, validate_pin
        validate_name(name)
        validate_host(host)
        validate_pin(expected)
        with self.lock():
            destination = self.reserve(name)
            try:
                if experimental_model:
                    result = pair(destination, host, expected, experimental_model=True)
                else:
                    result = pair(destination, host, expected)
            except OSError:
                if destination.exists():
                    raise ProfileLocalError('Named pairing finalization failed; complete config may exist. Retain PEMs and inspect locally; do not repeat provisioning') from None
                raise
            self._register_published(name, destination, result['firmware'])
            if make_default:
                self._select_published(name, destination)
            return {**result, 'name': name, 'default': self.read()['default'] == {'name': name}}

    def removal_preview(self, name):
        validate_name(name)
        data = self.read()
        if name not in data['profiles']:
            raise ProtocolError(UNKNOWN_PROFILE)
        entry = data['profiles'][name]
        return {'name': name, 'config_path': str(self.path(name)), 'entry': entry,
                'default': data['default'] == {'name': name},
                'files': [str(_owned_rel_path(self.path(name).parent, f)) for f in entry['owned_files']]}

    @staticmethod
    def _confirm_removal(preview, stdin, stderr):
        if not stdin.isatty():
            raise ProtocolError('Local removal requires terminal consent or --yes; no files changed')
        print(json.dumps({'local_removal_preview': preview}, ensure_ascii=True), file=stderr)
        print('Remove this local profile? Device credentials are not revoked. [y/N] ', end='', file=stderr, flush=True)
        try:
            answer = stdin.readline(32)
        except (EOFError, OSError):
            answer = ''
        if len(answer) == 32 or answer.strip().lower() not in ('y', 'yes'):
            raise ProtocolError('Local removal was not confirmed; no files changed')

    def _detach(self, name, data, preview):
        entry = data['profiles'].pop(name)
        if data['default'] == {'name': name}:
            data['default'] = None
        try:
            self.write(data)
        except OSError:
            registered = self._observed_registration(name)
            detached = None if registered is None else not registered
            outcome = self._outcome(detached, 'detached', 'still registered')
            result = {'name': name, 'registration_removed': detached, 'deleted_files': [],
                      'preserved_files': preview['files'], 'device_credentials_revoked': False, 'cleanup_failed': True}
            raise ProfileLocalError(f'Profile removal commit {outcome}; files retained. Inspect printer list and the managed directory locally; do not repeat provisioning', result) from None
        return entry

    def remove(self, name, yes=False, stdin=None, stderr=None):
        stdin = sys.stdin if stdin is None else stdin
        stderr = sys.stderr if stderr is None else stderr
        with self.lock(exclusive=False, create=False):
            preview = self.removal_preview(name)
        if not yes:
            self._confirm_removal(preview, stdin, stderr)
        with self.lock():
            if self.removal_preview(name) != preview:
                raise ProtocolError('Profile metadata changed after preview; inspect again before removal')
            data = self.read()
            references, uncertain = self._references(data, name)
            entry = self._detach(name, data, preview)
            return self._cleanup(name, entry, references, uncertain)

    def _references(self, data, removed):
        """Known retained configs only; any ambiguity conservatively retains PEMs."""
        references = set()
        uncertain = False
        for name in data['profiles']:
            if name == removed:
                continue
            try:
                references.add(_norm_ref(str(self.path(name).resolve(strict=True))))
                cfg = self.load(name, data)
                for filename in (cfg.client_cert, cfg.client_key):
                    references.update((
                        _norm_ref(os.path.abspath(filename)),
                        _norm_ref(str(Path(filename).resolve(strict=True))),
                    ))
            except (OSError, ValueError, TypeError, KeyError, ProtocolError):
                uncertain = True
        return references, uncertain

    @staticmethod
    def _exclusive_file(parent, entry_name, current, path, relative, references, uncertain):
        return (fs.is_private_regular_entry(parent, entry_name, current, require_single_link=True)
                and _norm_ref(path) not in references
                and (not uncertain or relative == CONFIG_FILE))

    def _cleanup_file(self, handle, root, relative, references, uncertain, deleted, preserved):
        parts = tuple(relative.split('/'))
        parent = handle
        path = str(_owned_rel_path(root, relative))
        try:
            if len(parts) == 2:
                parent = fs.open_relative_directory(
                    handle, parts[0], create=False, require_private=True, error_cls=ProfileLocalError
                )
            current = fs.stat_entry(parent, parts[-1])
            if not self._exclusive_file(parent, parts[-1], current, path, relative, references, uncertain):
                preserved.append(path)
                return False
            fs.unlink_entry(parent, parts[-1])
            deleted.append(path)
            fs.sync_directory(parent)
        except FileNotFoundError:
            return False
        except OSError:
            if path not in deleted:
                preserved.append(path)
            return True
        finally:
            if parent is not handle:
                parent.close()
        return False

    @staticmethod
    def _cleanup_directories(handle, root, directories, preserved):
        for directory in directories:
            try:
                fs.rmdir_entry(handle, directory)
            except FileNotFoundError:
                continue
            except OSError:
                preserved.append(str(root / directory))
        preserved.extend(str(root / f) for f in fs.listdir_entries(handle) if str(root / f) not in preserved)
        fs.sync_directory(handle)

    @staticmethod
    def _cleanup_root(root, preserved):
        try:
            with open_directory(root.parent) as parent:
                fs.rmdir_entry(parent, root.name)
                fs.sync_directory(parent)
        except OSError:
            if root.exists() and str(root) not in preserved:
                preserved.append(str(root))
            return not preserved
        return False

    @staticmethod
    def _cleanup_receipt(name, deleted, preserved, errors=False):
        return {'name': name, 'registration_removed': True, 'deleted_files': sorted(deleted),
                'preserved_files': sorted(set(preserved)), 'device_credentials_revoked': False,
                'cleanup_failed': errors}

    def _cleanup(self, name, entry, references, uncertain):
        # Enforce the ownership boundary here too, even for a direct internal caller.
        name = validate_name(name)
        owned_files = entry['owned_files']
        if not isinstance(owned_files, list) or any(
                not isinstance(relative, str) or not self._owned_name(relative) for relative in owned_files):
            raise ProtocolError('Unsafe managed cleanup manifest; preserve files for local review')
        root = self.path(name).parent
        deleted, preserved = [], []
        errors = False
        try:
            handle = open_directory(root)
        except FileNotFoundError:
            return self._cleanup_receipt(name, [], [])
        except OSError:
            return self._cleanup_receipt(name, [], [str(root)], True)
        try:
            for relative in owned_files:
                failed = self._cleanup_file(handle, root, relative, references, uncertain, deleted, preserved)
                errors |= failed
            directories = {f.split('/')[0] for f in owned_files if '/' in f}
            self._cleanup_directories(handle, root, directories, preserved)
        except OSError:
            preserved.append(str(root))
            errors = True
        finally:
            handle.close()
        errors |= self._cleanup_root(root, preserved)
        return self._cleanup_receipt(name, deleted, preserved, errors)
