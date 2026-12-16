"""Offline unit checks. No modem, private NAND, or VM needed."""
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from flashlab import passed, summarize
from program import BLOCK, fixture, parts
from stock import services


class TestLab(unittest.TestCase):
    def test_extents(self):
        body = fixture(b'kernel', b'hsqs')
        self.assertEqual(len(body), 34 * BLOCK)
        self.assertEqual(body[6:32*BLOCK], bytes(32*BLOCK-6))
        self.assertEqual(body[32*BLOCK+4:33*BLOCK], b'\xff'*(BLOCK-4))
        header = body[-BLOCK:]
        self.assertEqual(header[16:32], b'VM-ONLY-NO-FLASH')
        self.assertEqual(struct.unpack_from('<I', header, 164)[0], zlib.crc32(header[:164]))
        self.assertEqual(struct.unpack_from('<I', header, 64)[0], BLOCK)
        self.assertNotIn(b'ZXHN H196AV9', header)

    def test_reject_out_of_bounds(self):
        for k, r in [(b'', b'root'), (b'k', b''), (bytes((4 << 20)+1), b'r'),
                     (b'k', bytes(157*BLOCK+1))]:
            with self.assertRaises(RuntimeError):
                fixture(k, r)

    def test_no_guest_evidence(self):
        self.assertIsNone(services(bytes(1024)))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'example'
            path.write_text("echo FORM_''PRESENT\nHTTP/1.0 403 Forbidden\nKernel panic\n")
            result = summarize(path)
            self.assertFalse(result['luci_login'])
            self.assertFalse(result['squashfs'])
            self.assertEqual(result['errors']['panic'], 1)
            self.assertFalse(passed(result))

    def test_malformed_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'SHA256SUMS').write_text('bad input\n')
            with self.assertRaisesRegex(RuntimeError, 'manifest size'):
                parts(folder, folder)

    def test_reference_evidence(self):
        path = Path(__file__).resolve().parents[1] / 'docs/vm-lab-results.json'
        evidence = json.loads(path.read_text())
        rows = evidence['openwrt']
        self.assertEqual(len(rows), 10)
        self.assertEqual({(r['source'], r['boot']) for r in rows},
                         {(f'V9.0.0C{i}_VN1', boot) for i in (3, 5, 6, 10, 18)
                          for boot in (1, 2)})
        for row in rows:
            self.assertTrue(passed(row))
            self.assertEqual(row['initial_tmpfs'], row['boot'] == 1)
            for field in ('marker_ok', 'luci_login', 'outside_overlay_unchanged',
                          'readback_128_mib', 'overlay_jffs2', 'slot_a'):
                self.assertFalse(passed(dict(row, **{field: False})))
            for key in row['errors']:
                self.assertFalse(passed(dict(row, errors={key: 1})))
            self.assertFalse(passed(dict(row, http=500)))
        fault = evidence['negative_control']
        self.assertEqual(fault['panic'], 1)
        self.assertTrue(fault['root_mount_panic'] and fault['vfs_error_19'])
        self.assertFalse(fault['squashfs'] or fault['procd'] or fault['slot_a'])

    def test_anchors_required(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp)/'console'
            log.write_text('HTTP/1.0 403 Forbidden\nFORM_PRESENT\n')
            self.assertTrue(summarize(log)['luci_login'])
            self.assertFalse(summarize(log)['slot_a'])
            self.assertFalse(passed(summarize(log)))


if __name__ == '__main__':
    unittest.main()
