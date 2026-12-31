"""Exercise sweep orchestration with mocks, without simulating network latency."""
import contextlib
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
import sweep
from selftest import synthetic_directory


class SweepTests(unittest.TestCase):
    def test_config_signature(self):
        with synthetic_directory() as temp:
            path = temp / 'config.json'
            config = {'system': {'cpu': [{'single_dest': 0, 'num_packets_max': 1}],
                                  'redirect_paths': [{'host_paths': ['/first']}],
                                  'clk_domain': {'clock': [1000]}}}
            path.write_text(json.dumps(config))
            original = sweep.config_signature(temp)
            config['system']['cpu'][0].update(single_dest=3, num_packets_max=0)
            config['system']['redirect_paths'][0]['host_paths'] = ['/second']
            path.write_text(json.dumps(config))
            self.assertEqual(original, sweep.config_signature(temp))
            config['system']['clk_domain']['clock'] = [2000]
            path.write_text(json.dumps(config))
            self.assertNotEqual(original, sweep.config_signature(temp))

    def test_resume_and_reject_changes(self):
        with synthetic_directory() as temp:
            root, out = temp / 'gem5', temp / 'sweep'
            binary = root / sweep.BINARY
            binary.parent.mkdir(parents=True)
            binary.write_bytes(b'fake binary for orchestration test only')
            calls = []
            interrupt_at = [3]

            def fake_run(command, *_args):
                placement = command[-1]
                calls.append(placement)
                if len(calls) == interrupt_at[0]:
                    raise KeyboardInterrupt

            def fake_verified(target):
                return {'placement': (target / 'placement.txt').read_text().strip(),
                        'peak_directed_link_flits': 10, 'batch_cycles': 0}

            def invoke():
                with patch.object(sys, 'argv', ['sweep.py', '--gem5', str(root), '--output', str(out)]):
                    sweep.main()

            with contextlib.redirect_stdout(io.StringIO()), \
                 patch.object(sweep, 'prepare') as prepare, \
                 patch.object(sweep, 'run_command', side_effect=fake_run), \
                 patch.object(sweep, 'verified', side_effect=fake_verified), \
                 patch.object(sweep, 'config_signature', return_value='same') as signature, \
                 patch.object(sweep, 'save_reports') as reports:
                with self.assertRaises(KeyboardInterrupt):
                    invoke()
                self.assertEqual(calls, ['0000', '0001', '0002'])
                self.assertTrue((out / 'runs/0001/validated.json').exists())
                self.assertFalse((out / 'runs/0002/validated.json').exists())
                interrupt_at[0] = -1
                invoke()
                self.assertEqual(len(calls), 257)
                self.assertEqual(calls.count('0000'), 1)
                self.assertEqual(calls.count('0001'), 1)
                self.assertEqual(calls.count('0002'), 2)
                self.assertEqual(len(reports.call_args.args[1]), 256)
                self.assertIs(reports.call_args.args[2], True)
                invoke()
                self.assertEqual(len(calls), 257)
                self.assertEqual(prepare.call_count, 1)

                manifest_path = out / 'manifest.json'
                original = manifest_path.read_text()
                manifest = json.loads(original)
                manifest['sources_sha256']['traffic.py'] = 'changed'
                manifest_path.write_text(json.dumps(manifest))
                with self.assertRaisesRegex(ValueError, 'scripts changed'):
                    invoke()
                manifest_path.write_text(original)
                binary.write_bytes(b'changed binary')
                with self.assertRaisesRegex(ValueError, 'binary changed'):
                    invoke()
                binary.write_bytes(b'fake binary for orchestration test only')
                signature.side_effect = lambda target: 'changed' if target.name == '0001' else 'same'
                with self.assertRaisesRegex(ValueError, 'Configuration mismatch'):
                    invoke()
                self.assertEqual(len(calls), 257)


if __name__ == '__main__':
    unittest.main(verbosity=2)
