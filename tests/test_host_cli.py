"""Exercise the installed host command without touching a live host service."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'host'))
import codex_rc
import install


class HostCliTests(unittest.TestCase):
    def test_forwards_pair_and_bridge_arguments(self):
        with patch('lan_server.command') as command:
            self.assertEqual(codex_rc.main(['pair']), 0)
            self.assertEqual(command.await_args.args[0].action, 'code')
            self.assertEqual(codex_rc.main(['pair', 'start', '--bind', '127.0.0.1', '--port', '12345']), 0)
            args = command.await_args.args[0]
            self.assertEqual((args.action, args.bind, args.port), ('start', '127.0.0.1', 12345))
            self.assertEqual(codex_rc.main(['pair', 'revoke', 'board-id']), 0)
            self.assertEqual(command.await_args.args[0].device, 'board-id')
        with patch('bridge.run') as run:
            self.assertEqual(codex_rc.main(['bridge', '--socket', 'test socket', '--check']), 0)
            run.assert_awaited_once_with(Path('test socket'), True)
            self.assertEqual(codex_rc.main(['bridge']), 0)
            self.assertFalse(run.await_args.args[1])

    def test_fresh_install_and_upgrade(self):
        with tempfile.TemporaryDirectory(prefix='codex rc ') as temp:
            base = Path(temp)
            env = {'LOCALAPPDATA': temp, 'XDG_DATA_HOME': temp, 'CODEX_RC_LAN_DIR': str(base / 'lan')}
            with patch.dict(os.environ, env), patch.object(Path, 'home', return_value=base), \
                    patch.object(install, 'executable', return_value=Path(sys.executable)), \
                    patch('install.subprocess.check_call'), redirect_stdout(StringIO()):
                install.main([])
                if os.name == 'nt':
                    bin_dir, suffix = install.install_root() / 'bin', '.cmd'
                else:
                    bin_dir, suffix = base / '.local' / 'bin', ''
                rc = bin_dir / ('codex-rc' + suffix)
                self.assertEqual(list(bin_dir.iterdir()), [rc])

                def invoke(*args):
                    return subprocess.run(args, cwd=temp, capture_output=True, text=True, timeout=10)

                for command, usage in (([], 'codex-rc'), (['pair', '--help'], 'codex-rc pair'),
                                       (['bridge', '--help'], 'codex-rc bridge')):
                    result = invoke(rc, *command)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('usage: ' + usage, result.stdout)
                self.assertEqual(invoke(rc, 'unknown').returncode, 2)
                stopped = invoke(rc, 'pair', 'devices')
                self.assertEqual(stopped.returncode, 1)
                self.assertIn('pairing service is stopped', stopped.stderr)
                self.assertFalse((base / 'lan').exists())

                # These are the same launchers written by the previous installer.
                install.main(['--legacy-launchers'])
                install.main([])
                for verb in ('pair', 'bridge'):
                    result = invoke(bin_dir / f'codex-rc-{verb}{suffix}', '--help')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn('usage: codex-rc ' + verb, result.stdout)


if __name__ == '__main__':
    unittest.main()
