"""Exercise the target helpers on a fake board. No devices or network required."""
import hashlib
import json
from pathlib import Path
import runpy
import struct
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[2]
FILES = ROOT / 'files/am6bplus'
WIFI = runpy.run_path(str(FILES / 'usr/sbin/am6bplus-wifi-firmware'))


class WifiFirmware(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'source'
        self.source.mkdir()
        self.spec = json.loads((ROOT / 'scripts/am6bplus/assets.lock.json').read_text())['wifi_on_device']
        self.assertRegex(self.spec['commit'], r'^[a-f0-9]{40}$')
        self.assertEqual(set(self.spec['files']), set(WIFI['NAMES']))
        for name, digest in self.spec['files'].items():
            self.assertRegex(digest, r'^[a-f0-9]{64}$')
            data = name.encode()
            (self.source / name).write_bytes(data)
            self.spec['files'][name] = hashlib.sha256(data).hexdigest()
        compatible = self.root / 'sys/firmware/devicetree/base/compatible'
        compatible.parent.mkdir(parents=True)
        compatible.write_bytes(b'ugoos,am6-plus\0amlogic,s922x\0')
        self.id_file = self.root / 'sys/bus/sdio/devices/mmc0/uevent'
        self.id_file.parent.mkdir(parents=True)
        self.id_file.write_bytes(b'SDIO_ID=02D0:AAE8\n')
        self.autoload = self.root / 'etc/modules.d/31-am6bplus-wifi'

    def test_import_idempotent_checked_and_no_automatic_ap(self):
        with patch('subprocess.check_output') as fetch:
            self.assertEqual(WIFI['install'](self.root, self.spec, self.source), 5)
            self.assertEqual(WIFI['install'](self.root, self.spec, self.source), 0)
            self.assertEqual(WIFI['install'](self.root, self.spec, check=True), 0)
            fetch.assert_not_called()
        setting = 'brcmfmac alternative_fw_path=am6bplus-bcm43752a2-' + self.spec['commit'][:7] + '\n'
        self.assertEqual(self.autoload.read_text(), setting)
        self.assertEqual((self.root / 'etc/modprobe.d/am6bplus-wifi.conf').read_text(), 'options ' + setting)
        self.assertFalse((self.root / 'etc/config/wireless').exists())

    def test_wrong_hardware_rejected_before_download(self):
        self.id_file.write_text('SDIO_ID=02D0:0001\n')
        with patch('subprocess.check_output') as fetch, self.assertRaisesRegex(SystemExit, 'SDIO'):
            WIFI['install'](self.root, self.spec)
        fetch.assert_not_called()

    def test_download_is_pinned_and_all_hashes_checked_before_writing(self):
        payloads = [name.encode() for name in WIFI['NAMES']]
        payloads[-1] = b'wrong revision'
        with patch('subprocess.check_output', side_effect=payloads) as fetch:
            with self.assertRaisesRegex(SystemExit, 'checksum mismatch'):
                WIFI['install'](self.root, self.spec)
        for name, call in zip(WIFI['NAMES'], fetch.call_args_list, strict=True):
            self.assertEqual(call.args[0][-1], f"{WIFI['SOURCE']}/{self.spec['commit']}/firmware/brcm/{name}")
        self.assertFalse((self.root / 'lib').exists())
        self.assertFalse(self.autoload.exists())

    def test_conflicting_boot_config_is_preserved(self):
        self.autoload.parent.mkdir(parents=True)
        self.autoload.write_bytes(b'custom\n')
        with self.assertRaisesRegex(SystemExit, 'Refusing to replace'):
            WIFI['install'](self.root, self.spec, self.source)
        self.assertEqual(self.autoload.read_bytes(), b'custom\n')
        self.assertFalse((self.root / 'lib').exists())


class LanChecksum(unittest.TestCase):
    def setUp(self):
        with patch.dict('sys.modules', {'fcntl': Mock()}):
            self.configure = runpy.run_path(str(FILES / 'usr/libexec/eth0-tx-checksum.py'))['configure']

    def test_other_driver_is_never_modified(self):
        with patch.object(Path, 'resolve', return_value=Path('/drivers/r8152')), \
                patch('socket.socket') as sock, self.assertRaisesRegex(RuntimeError, 'driver'):
            self.configure('software')
        sock.assert_not_called()

    def test_only_ip_tx_bits_changed_and_checked(self):
        indexes = {'tx-checksum-ipv4': 2, 'tx-checksum-ipv6': 37}

        def state(active):
            return {k: dict(active=active, wanted=active, fixed=False, available=True) for k in indexes}

        request = Mock()
        with patch.object(Path, 'resolve', return_value=Path('/drivers/meson8b-dwmac')), \
                patch('socket.socket'), patch.dict(self.configure.__globals__, {
                    'layout': Mock(return_value=(2, indexes)), 'request': request,
                    'inspect': Mock(side_effect=[state(True), state(False), state(False), state(False)]),
                }):
            self.assertTrue(self.configure('software')['changed'])
            self.assertFalse(self.configure('software')['changed'])
        self.assertEqual(request.call_count, 1)
        self.assertEqual(struct.unpack('=6I', request.call_args.args[1]), (0x3b, 2, 4, 0, 32, 0))
