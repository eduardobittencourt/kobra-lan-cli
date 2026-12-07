"""Completion is static metadata, never a dynamic device inventory."""
import contextlib
import io
import os
if os.name != 'nt':
    import pty
else:
    pty = None
import select
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from kobra_lan.cli import build_parser, main
from kobra_lan.completions import generate, metadata


def read_terminal(master):
    output = b''
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if not select.select([master], [], [], max(0, deadline - time.monotonic()))[0]:
            break
        try:
            chunk = os.read(master, 65536)
        except OSError:
            break
        if not chunk:
            break
        output += chunk
    return output


class CompletionTests(unittest.TestCase):
    def test_offline_generation_covers_parser_metadata(self):
        pair_help = io.StringIO()
        with patch('kobra_lan.cli.Registry') as registry, \
                patch('socket.create_connection', side_effect=AssertionError('network forbidden')), \
                contextlib.redirect_stdout(pair_help):
            with self.assertRaises(SystemExit) as exited:
                main(['printer', 'pair', '--help'])
        self.assertEqual(exited.exception.code, 0)
        registry.assert_not_called()
        self.assertIn('--experimental-model', pair_help.getvalue())
        self.assertIn('20024-20029', pair_help.getvalue())

        parser = build_parser()
        nodes = metadata(parser)
        for shell in ('bash', 'zsh', 'fish'):
            out = io.StringIO()
            with patch('kobra_lan.cli.Registry') as registry, \
                    patch('socket.create_connection', side_effect=AssertionError('network forbidden')), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(main(['--json', 'completion', shell]), 0)
            registry.assert_not_called()
            script = out.getvalue()
            self.assertIn('printer:discover', script)
            self.assertIn('printer discover:--timeout', script)
            self.assertIn('printer discover:--interface', script)
            self.assertIn('files:preview', script)
            self.assertIn('files:delete', script)
            self.assertIn('light:status', script)
            self.assertIn('light:on', script)
            self.assertIn('light:off', script)
            self.assertIn('camera:status', script)
            self.assertIn('camera:snapshot', script)
            self.assertIn('camera:pipe', script)
            if shell == 'fish':
                self.assertTrue(any('xprinter pair' in line and line.endswith(' -l experimental-model')
                                    for line in script.splitlines()))
                self.assertTrue(any('xprinter discover' in line and ' -l timeout -r' in line
                                    for line in script.splitlines()))
                self.assertTrue(any('xprinter discover' in line and ' -l interface -r' in line
                                    for line in script.splitlines()))
                self.assertTrue(any('xfiles preview' in line and ' -l output -r -F' in line
                                    for line in script.splitlines()))
                self.assertTrue(any('xfiles preview' in line and ' -l kind -r -a' in line
                                    and 'preview' in line and 'thumbnail' in line
                                    for line in script.splitlines()))
                self.assertTrue(any('xfiles preview' in line and line.endswith(' -l active')
                                    for line in script.splitlines()))
                self.assertTrue(any('xfiles preview' in line and line.endswith(' -l overwrite')
                                    for line in script.splitlines()))
                self.assertTrue(any('xfiles delete' in line and line.endswith(' -l execute')
                                    for line in script.splitlines()))
                self.assertTrue(any('xcamera snapshot' in line and ' -l output -r -F' in line
                                    for line in script.splitlines()))
                self.assertTrue(any('xprint watch' in line and ' -l timeout -r' in line
                                    for line in script.splitlines()))
                self.assertTrue(any('xprint watch' in line and line.endswith(' -l quiet')
                                    for line in script.splitlines()))
            else:
                self.assertTrue(any("'printer pair') candidates=" in line
                                    and '--experimental-model' in line
                                    for line in script.splitlines()))
                self.assertTrue(any("'printer discover') candidates=" in line
                                    and '--timeout' in line and '--interface' in line
                                    for line in script.splitlines()))
                self.assertIn("'files preview:--output')", script)
                self.assertIn("'files preview:--kind')", script)
                self.assertTrue(any("'files preview') candidates=" in line
                                    and '--active' in line and '--kind' in line
                                    and '--output' in line and '--overwrite' in line
                                    for line in script.splitlines()))
                self.assertIn("'files delete') candidates='-h --help --execute'", script)
                self.assertIn("'camera snapshot:--output')", script)
                self.assertTrue(any("'print watch') candidates=" in line
                                    and '--timeout' in line and '--quiet' in line
                                    for line in script.splitlines()))
            for command in ('plan', 'start'):
                if shell == 'fish':
                    lines = [line for line in script.splitlines()
                             if line.startswith('complete ') and f'xprint {command}' in line]
                    self.assertTrue(any(' -l slot-map -r' in line for line in lines))
                    self.assertFalse(any(' -l slot ' in line + ' ' for line in lines))
                else:
                    line, = (line for line in script.splitlines()
                             if f"'print {command}') candidates=" in line)
                    options = line.split("'")[3].split()
                    self.assertIn('--slot-map', options)
                    self.assertNotIn('--slot', options)
            for node in nodes.values():
                for name in node['commands']:
                    self.assertIn(name, script)
                for flag, option in node['options'].items():
                    self.assertIn(flag.lstrip('-') if shell == 'fish' else flag, script)
                    for choice in option['choices']:
                        self.assertIn(choice, script)
            self.assertNotIn('schema_version', script)
            self.assertNotIn('$(kobra-lan', script)
            self.assertNotIn('(kobra-lan ', script)

    def test_bash_sources_and_completes_root_nested_choices_and_files(self):
        if os.name == 'nt' or not shutil.which('bash'):
            self.skipTest('POSIX bash unavailable: native smoke test not performed')
        base_script = generate(build_parser(), 'bash')
        self.assertNotIn('mapfile', base_script)
        self.assertIn('type compopt >/dev/null 2>&1 && compopt -o filenames', base_script)
        script = base_script + '''
compopt() { printf 'filename-mode:%s\\n' "$*"; }
COMP_WORDS=(kobra-lan --json --printer bench files ''); COMP_CWORD=5
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
printf 'files:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan files delete a.gcode --ex); COMP_CWORD=4
_kobra_lan; printf 'files delete:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan files preview --ac); COMP_CWORD=3
_kobra_lan; printf 'files-preview:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan files preview --ov); COMP_CWORD=3
_kobra_lan; printf 'files-preview:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan files preview --kind ''); COMP_CWORD=4
_kobra_lan; printf 'files-preview-kind:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan files preview --output pypro); COMP_CWORD=4
_kobra_lan; printf 'files-preview-file:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan printer ''); COMP_CWORD=2
_kobra_lan; printf 'printer:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan printer discover --int); COMP_CWORD=3
_kobra_lan; printf 'printer-discover:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan printer discover --time); COMP_CWORD=3
_kobra_lan; printf 'printer-discover:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan sl); COMP_CWORD=1
_kobra_lan; printf 'root:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan slots ''); COMP_CWORD=2
_kobra_lan; printf 'slots:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan li); COMP_CWORD=1
_kobra_lan; printf 'root:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan light ''); COMP_CWORD=2
_kobra_lan; printf 'light:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan cam); COMP_CWORD=1
_kobra_lan; printf 'root:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan camera ''); COMP_CWORD=2
_kobra_lan; printf 'camera:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan camera snapshot --out); COMP_CWORD=3
_kobra_lan; printf 'camera-snap:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan camera snapshot --no-); COMP_CWORD=3
_kobra_lan; printf 'camera-snap:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan camera snapshot --output pypro); COMP_CWORD=4
_kobra_lan; printf 'camera-snap-file:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan camera pipe --max); COMP_CWORD=3
_kobra_lan; printf 'camera-pipe:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan print plan test.gcode --auto-leveling o); COMP_CWORD=5
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan print wa); COMP_CWORD=2
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan print watch --time); COMP_CWORD=3
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan print watch --qu); COMP_CWORD=3
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan jobs ''); COMP_CWORD=2
_kobra_lan; printf 'jobs:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan jobs list --kind ''); COMP_CWORD=4
_kobra_lan; printf 'kind:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan jobs list --lim); COMP_CWORD=3
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
for sub in plan start; do
  COMP_WORDS=(kobra-lan print "$sub" a.gcode --rep); COMP_CWORD=4
  _kobra_lan; printf '%s:%s\\n' "$sub" "${COMPREPLY[@]}"
done
COMP_WORDS=(kobra-lan print ''); COMP_CWORD=2
_kobra_lan; printf 'print:%s\\n' "${COMPREPLY[@]}"
for sub in pause resume cancel; do
  COMP_WORDS=(kobra-lan print "$sub" --ex); COMP_CWORD=3
  _kobra_lan; printf '%s:%s\\n' "$sub" "${COMPREPLY[@]}"
  COMP_WORDS=(kobra-lan print "$sub" --fi); COMP_CWORD=3
  _kobra_lan; printf '%s:%s\\n' "$sub" "${COMPREPLY[@]}"
done
COMP_WORDS=(kobra-lan --j); COMP_CWORD=1
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan gcode inspect pypro); COMP_CWORD=3
_kobra_lan; printf '%s\\n' "${COMPREPLY[@]}"
'''
        process = subprocess.run(['bash', '--noprofile', '--norc'], input=script, text=True, capture_output=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, '')
        for expected in ('list', 'info', 'upload', 'on', 'off', 'watch', '--timeout', '--quiet', '--json', 'pyproject.toml',
                         'printer:discover', 'printer-discover:--interface', 'printer-discover:--timeout',
                         'root:slots', 'slots:list', 'root:light', 'light:status', 'light:on', 'light:off',
                         'root:camera', 'camera:status', 'camera:snapshot', 'camera:pipe',
                         'camera-snap:--output', 'camera-snap:--no-start-capture', 'camera-snap-file:pyproject.toml',
                         'camera-pipe:--max-bytes', 'files:preview', 'files:delete', 'files delete:--execute',
                         'files-preview:--active', 'files-preview:--overwrite',
                         'files-preview-kind:preview', 'files-preview-kind:thumbnail',
                         'files-preview-file:pyproject.toml',
                         'plan:--reprint-from', 'start:--reprint-from',
                         'print:pause', 'print:resume', 'print:cancel',
                         'pause:--execute', 'pause:--filename', 'resume:--execute', 'resume:--filename',
                         'cancel:--execute', 'cancel:--filename',
                         'jobs:list', 'jobs:info', 'kind:all', 'kind:start', 'kind:observation', '--limit'):
            self.assertIn(expected, process.stdout.splitlines())
        self.assertIn('filename-mode:-o filenames', process.stdout.splitlines())

        # Simulate Bash 3.2 (missing compopt builtin/function) and verify clean completion with empty stderr.
        no_compopt = (
            'enable -n compopt 2>/dev/null || true\n'
            'unset -f compopt 2>/dev/null || true\n'
            + base_script
            + '''
COMP_WORDS=(kobra-lan gcode inspect pypro); COMP_CWORD=3
_kobra_lan; printf 'pos-file:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan camera snapshot --output pypro); COMP_CWORD=4
_kobra_lan; printf 'opt-file:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan print plan test.gcode --auto-leveling o); COMP_CWORD=5
_kobra_lan; printf 'choice:%s\\n' "${COMPREPLY[@]}"
COMP_WORDS=(kobra-lan files delete a.gcode --ex); COMP_CWORD=4
_kobra_lan; printf 'flag:%s\\n' "${COMPREPLY[@]}"
'''
        )
        process_no_compopt = subprocess.run(
            ['bash', '--noprofile', '--norc'], input=no_compopt, text=True, capture_output=True
        )
        self.assertEqual(process_no_compopt.returncode, 0, process_no_compopt.stderr)
        self.assertEqual(process_no_compopt.stderr, '')
        for expected in ('pos-file:pyproject.toml', 'opt-file:pyproject.toml',
                         'choice:on', 'choice:off', 'flag:--execute'):
            self.assertIn(expected, process_no_compopt.stdout.splitlines())

    def test_bash_readline_inserts_spaced_paths_as_single_arguments(self):
        if pty is None or not shutil.which('bash'):
            self.skipTest('POSIX pty/bash unavailable: interactive completion test not performed')
        for disable_compopt in (False, True):
            with self.subTest(disable_compopt=disable_compopt), tempfile.TemporaryDirectory() as directory:
                from pathlib import Path
                root = Path(directory)
                script = root / 'completion.bash'
                script.write_text(generate(build_parser(), 'bash'))
                (root / 'model with spaces.gcode').write_text('synthetic')
                (root / 'config with spaces.json').write_text('{}')
                master, slave = pty.openpty()
                process = subprocess.Popen(['bash', '--noprofile', '--norc', '-i'], cwd=root,
                                           stdin=slave, stdout=slave, stderr=slave,
                                           env={**os.environ, 'TERM': 'dumb', 'PS1': ''})
                os.close(slave)
                try:
                    preamble = (
                        "enable -n compopt 2>/dev/null || true\n"
                        "unset -f compopt 2>/dev/null || true\n"
                        if disable_compopt else ""
                    )
                    commands = (
                        preamble
                        + "source completion.bash\n"
                        + "kobra-lan() { printf 'OPERAND:<%s>\\n' \"$@\"; }\n"
                        + "kobra-lan gcode inspect model\t\n"
                        + "kobra-lan --config config\t\nexit\n"
                    )
                    os.write(master, commands.encode())
                    output = read_terminal(master)
                    self.assertEqual(process.wait(timeout=2), 0, output)
                    self.assertIn(b'OPERAND:<model with spaces.gcode>\r\n', output)
                    self.assertIn(b'OPERAND:<config with spaces.json>\r\n', output)
                finally:
                    os.close(master)
                    if process.poll() is None:
                        process.kill()
                        process.wait()

    def test_fish_sources_and_completes_offline(self):
        if not shutil.which('fish'):
            self.skipTest('fish unavailable: native smoke test not performed')
        script = generate(build_parser(), 'fish')
        script += '''
complete -C 'kobra-lan --json --printer bench files '
for item in (complete -C 'kobra-lan files ')
  printf 'files:%s\\n' $item
end
for item in (complete -C 'kobra-lan files delete a.gcode --ex')
  printf 'files delete:%s\\n' $item
end
for item in (complete -C 'kobra-lan files preview --ac')
  printf 'files-preview:%s\\n' $item
end
for item in (complete -C 'kobra-lan files preview --kind ')
  printf 'files-preview-kind:%s\\n' $item
end
for item in (complete -C 'kobra-lan printer ')
  printf 'printer:%s\\n' $item
end
for item in (complete -C 'kobra-lan printer discover --int')
  printf 'printer-discover:%s\\n' $item
end
for item in (complete -C 'kobra-lan printer discover --time')
  printf 'printer-discover:%s\\n' $item
end
for item in (complete -C 'kobra-lan sl')
  printf 'root:%s\\n' $item
end
for item in (complete -C 'kobra-lan slots ')
  printf 'slots:%s\\n' $item
end
for item in (complete -C 'kobra-lan li')
  printf 'root:%s\\n' $item
end
for item in (complete -C 'kobra-lan light ')
  printf 'light:%s\\n' $item
end
for item in (complete -C 'kobra-lan cam')
  printf 'root:%s\\n' $item
end
for item in (complete -C 'kobra-lan camera ')
  printf 'camera:%s\\n' $item
end
for item in (complete -C 'kobra-lan camera snapshot --no-')
  printf 'camera-snap:%s\\n' $item
end
for item in (complete -C 'kobra-lan camera pipe --max')
  printf 'camera-pipe:%s\\n' $item
end
complete -C 'kobra-lan print plan a.gcode --auto-leveling o'
complete -C 'kobra-lan print wa'
complete -C 'kobra-lan print watch --time'
complete -C 'kobra-lan print watch --qu'
for item in (complete -C 'kobra-lan jobs ')
  printf 'jobs:%s\\n' $item
end
for item in (complete -C 'kobra-lan jobs list --kind ')
  printf 'kind:%s\\n' $item
end
complete -C 'kobra-lan jobs list --lim'
for sub in plan start
  printf '%s:%s\\n' $sub (complete -C "kobra-lan print $sub a.gcode --rep")
end
for item in (complete -C 'kobra-lan print ')
  printf 'print:%s\\n' $item
end
for sub in pause resume cancel
  printf '%s:%s\\n' $sub (complete -C "kobra-lan print $sub --ex")
  printf '%s:%s\\n' $sub (complete -C "kobra-lan print $sub --fi")
end
complete -C 'kobra-lan --j'
'''
        process = subprocess.run(['fish', '--no-config'], input=script, text=True, capture_output=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, '')
        for expected in ('list', 'info', 'upload', 'on', 'off', 'watch', '--timeout', '--quiet', '--json',
                         'printer:discover', 'printer-discover:--interface', 'printer-discover:--timeout',
                         'root:slots', 'slots:list', 'root:light', 'light:status', 'light:on', 'light:off',
                         'root:camera', 'camera:status', 'camera:snapshot', 'camera:pipe',
                         'camera-snap:--no-start-capture', 'camera-pipe:--max-bytes',
                         'files:preview', 'files:delete', 'files delete:--execute',
                         'files-preview:--active', 'files-preview-kind:preview', 'files-preview-kind:thumbnail',
                         'plan:--reprint-from', 'start:--reprint-from',
                         'print:pause', 'print:resume', 'print:cancel',
                         'pause:--execute', 'pause:--filename', 'resume:--execute', 'resume:--filename',
                         'cancel:--execute', 'cancel:--filename',
                         'jobs:list', 'jobs:info', 'kind:all', 'kind:start', 'kind:observation', '--limit'):
            self.assertIn(expected, [line.split('\t')[0] for line in process.stdout.splitlines()])

    def test_zsh_sources_and_calls_completion_without_device_commands(self):
        if not shutil.which('zsh'):
            self.skipTest('zsh unavailable: native smoke test not performed')
        script = 'autoload -Uz compinit; compinit -D\n' + generate(build_parser(), 'zsh')
        # Capture candidates while calling the actual generated function.
        script += '''
compadd() { print -l -- "$@"; }
_files() { print local-files; }
words=(kobra-lan --json files ''); CURRENT=4
_kobra_lan
for candidate in $(_kobra_lan); do print -r -- "files:$candidate"; done
words=(kobra-lan files delete a.gcode --ex); CURRENT=5
for candidate in $(_kobra_lan); do print -r -- "files delete:$candidate"; done
words=(kobra-lan files preview --ac); CURRENT=4
for candidate in $(_kobra_lan); do print -r -- "files-preview:$candidate"; done
words=(kobra-lan files preview --kind ''); CURRENT=5
for candidate in $(_kobra_lan); do print -r -- "files-preview-kind:$candidate"; done
words=(kobra-lan printer ''); CURRENT=3
for candidate in $(_kobra_lan); do print -r -- "printer:$candidate"; done
words=(kobra-lan printer discover --int); CURRENT=4
for candidate in $(_kobra_lan); do print -r -- "printer-discover:$candidate"; done
words=(kobra-lan printer discover --time); CURRENT=4
for candidate in $(_kobra_lan); do print -r -- "printer-discover:$candidate"; done
words=(kobra-lan sl); CURRENT=2
for candidate in $(_kobra_lan); do print -r -- "root:$candidate"; done
words=(kobra-lan slots ''); CURRENT=3
for candidate in $(_kobra_lan); do print -r -- "slots:$candidate"; done
words=(kobra-lan li); CURRENT=2
for candidate in $(_kobra_lan); do print -r -- "root:$candidate"; done
words=(kobra-lan light ''); CURRENT=3
for candidate in $(_kobra_lan); do print -r -- "light:$candidate"; done
words=(kobra-lan cam); CURRENT=2
for candidate in $(_kobra_lan); do print -r -- "root:$candidate"; done
words=(kobra-lan camera ''); CURRENT=3
for candidate in $(_kobra_lan); do print -r -- "camera:$candidate"; done
words=(kobra-lan camera snapshot --no-); CURRENT=4
for candidate in $(_kobra_lan); do print -r -- "camera-snap:$candidate"; done
words=(kobra-lan camera pipe --max); CURRENT=4
for candidate in $(_kobra_lan); do print -r -- "camera-pipe:$candidate"; done
words=(kobra-lan print plan a.gcode --auto-leveling o); CURRENT=6
_kobra_lan
words=(kobra-lan print wa); CURRENT=3
_kobra_lan
words=(kobra-lan print watch --time); CURRENT=4
_kobra_lan
words=(kobra-lan print watch --qu); CURRENT=4
_kobra_lan
words=(kobra-lan jobs ''); CURRENT=3
for candidate in $(_kobra_lan); do print -r -- "jobs:$candidate"; done
words=(kobra-lan jobs list --kind ''); CURRENT=5
for candidate in $(_kobra_lan); do print -r -- "kind:$candidate"; done
words=(kobra-lan jobs list --lim); CURRENT=4
_kobra_lan
for sub in plan start; do
  words=(kobra-lan print "$sub" a.gcode --rep); CURRENT=5
  for candidate in $(_kobra_lan); do print -r -- "$sub:$candidate"; done
done
words=(kobra-lan print ''); CURRENT=3
for candidate in $(_kobra_lan); do print -r -- "print:$candidate"; done
for sub in pause resume cancel; do
  words=(kobra-lan print "$sub" --ex); CURRENT=4
  for candidate in $(_kobra_lan); do print -r -- "$sub:$candidate"; done
  words=(kobra-lan print "$sub" --fi); CURRENT=4
  for candidate in $(_kobra_lan); do print -r -- "$sub:$candidate"; done
done
words=(kobra-lan --j); CURRENT=2
_kobra_lan
'''
        process = subprocess.run(['zsh', '-f'], input=script, text=True, capture_output=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stderr, '')
        for expected in ('list', 'info', 'upload', 'on', 'off', 'watch', '--timeout', '--quiet', '--json',
                         'printer:discover', 'printer-discover:--interface', 'printer-discover:--timeout',
                         'root:slots', 'slots:list', 'root:light', 'light:status', 'light:on', 'light:off',
                         'root:camera', 'camera:status', 'camera:snapshot', 'camera:pipe',
                         'camera-snap:--no-start-capture', 'camera-pipe:--max-bytes',
                         'files:preview', 'files:delete', 'files delete:--execute',
                         'files-preview:--active', 'files-preview-kind:preview', 'files-preview-kind:thumbnail',
                         'plan:--reprint-from', 'start:--reprint-from',
                         'print:pause', 'print:resume', 'print:cancel',
                         'pause:--execute', 'pause:--filename', 'resume:--execute', 'resume:--filename',
                         'cancel:--execute', 'cancel:--filename',
                         'jobs:list', 'jobs:info', 'kind:all', 'kind:start', 'kind:observation', '--limit'):
            self.assertIn(expected, process.stdout.splitlines())

    def test_zsh_completes_local_files_natively_without_stubs(self):
        if pty is None or not shutil.which('zsh'):
            self.skipTest('POSIX pty/zsh unavailable: native smoke test not performed')
        with tempfile.TemporaryDirectory() as directory:
            from pathlib import Path
            root = Path(directory)
            (root / 'completion.zsh').write_text(generate(build_parser(), 'zsh'))
            (root / 'frame with spaces.jpg').write_text('synthetic')
            (root / 'model with spaces.gcode').write_text('synthetic')
            master, slave = pty.openpty()
            env = {
                **os.environ,
                'TERM': 'dumb',
                'PS1': '',
                'PROMPT': '',
                'RPROMPT': '',
                'ZDOTDIR': str(root),
                'HOME': str(root),
            }
            process = subprocess.Popen(
                ['zsh', '-f', '-i'], cwd=root, stdin=slave, stdout=slave, stderr=slave, env=env
            )
            os.close(slave)
            try:
                commands = (
                    "setopt NO_BEEP\n"
                    "autoload -Uz compinit; compinit -u -D\n"
                    "source completion.zsh\n"
                    "kobra-lan() { printf 'OPERAND:<%s>\\n' \"$@\"; }\n"
                    "kobra-lan camera snapshot --output frame\t\n"
                    "kobra-lan gcode inspect model\t\n"
                    "exit\n"
                )
                os.write(master, commands.encode())
                output = read_terminal(master)
                self.assertEqual(process.wait(timeout=2), 0, output)
                self.assertIn(b'OPERAND:<frame with spaces.jpg>\r\n', output)
                self.assertIn(b'OPERAND:<model with spaces.gcode>\r\n', output)
            finally:
                os.close(master)
                if process.poll() is None:
                    process.kill()
                    process.wait()
