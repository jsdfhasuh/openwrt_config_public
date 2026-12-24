import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('finish_packit', ROOT / 'scripts/am6bplus/finish-packit-rootfs.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class TestPackitModules(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.kernel = '6.6.124-flippy-94+'
        self.modules = self.root / 'lib/modules' / self.kernel
        self.modules.mkdir(parents=True)
        self.lock = json.loads((ROOT / 'scripts/am6bplus/assets.lock.json').read_text())
        for name in set(module.MODULES) | module.REQUIRED_DRIVERS:
            if name != 'tun':
                (self.modules / f'{name}.ko').touch()
        self.wifi = self.modules / 'brcmfmac.ko'
        self.wifi.write_bytes(b'\0parmtype=alternative_fw_path:string\0')
        (self.modules / 'modules.builtin').write_text('kernel/drivers/net/tun.ko\n')
        self.firmware = self.root / 'lib/firmware/rtl_nic/rtl8153b-2.fw'
        self.firmware.parent.mkdir(parents=True)
        self.firmware.write_bytes(b'firmware-fixture')
        self.hcd = self.root / 'lib/firmware/brcm/BCM4362A2.hcd'
        self.hcd.parent.mkdir()
        self.hcd.write_bytes(b'bluetooth-fixture')
        self.lock['bluetooth_hcd_sha256'] = hashlib.sha256(self.hcd.read_bytes()).hexdigest()
        for name in ['modules.d', 'modules-boot.d']:
            directory = self.root / 'etc' / name
            directory.mkdir(parents=True)
            (directory / 'old-armsr').write_text('old_driver\n')
        patcher = patch.object(module.subprocess, 'run')
        self.depmod = patcher.start()
        self.addCleanup(patcher.stop)

    def configure(self):
        module.configure_modules(self.root, self.kernel, self.lock)

    def test_boot_loads_board_peripherals_and_defers_wifi(self):
        self.configure()
        lines = (self.root / 'etc/modules.d/20-am6bplus').read_text().splitlines()
        for name in ['r8152', 'hci_uart', 'snd_usb_audio', 'zram']:
            self.assertEqual(lines.count(name), 1)
        self.assertNotIn('brcmfmac', lines)
        self.assertIn('tun', lines)
        self.assertIn('USB_RTL8152', module.REQUIRED)
        for name in ['modules.d', 'modules-boot.d']:
            self.assertEqual((self.root / 'etc' / f'{name}.armsr-disabled/old-armsr').read_text(),
                             'old_driver\n')
            self.assertFalse((self.root / 'etc' / name / 'old-armsr').exists())
        self.depmod.assert_called_once_with(['depmod', '-b', str(self.root), self.kernel], check=True)

    def test_missing_driver_fails_before_replacing_autoload(self):
        (self.modules / 'r8152.ko').unlink()
        with self.assertRaisesRegex(SystemExit, 'Missing selected modules:.*r8152'):
            self.configure()
        self.assert_original_autoload()

    def test_missing_firmware_fails_before_replacing_autoload(self):
        self.firmware.unlink()
        with self.assertRaisesRegex(SystemExit, 'RTL8153B firmware missing'):
            self.configure()
        self.assert_original_autoload()

    def test_builtin_r8152_is_supported(self):
        (self.modules / 'r8152.ko').unlink()
        (self.modules / 'modules.builtin').write_text('kernel/drivers/net/tun.ko\nkernel/drivers/net/usb/r8152.ko\n')
        self.configure()
        self.assertIn('r8152', (self.root / 'etc/modules.d/20-am6bplus').read_text().splitlines())

    def test_repeated_adaptation_is_rejected(self):
        self.configure()
        with self.assertRaisesRegex(SystemExit, 'Duplicate adaptation'):
            self.configure()

    def test_packit_flat_symlink_and_nested_wifi_are_one_driver(self):
        driver = self.modules / 'kernel/drivers/net/wireless/broadcom/brcm80211/brcmfmac/brcmfmac.ko'
        driver.parent.mkdir(parents=True)
        self.wifi.rename(driver)
        self.wifi.symlink_to(driver.relative_to(self.modules))
        self.configure()
        self.assertTrue(self.wifi.samefile(driver))
        self.depmod.assert_called_once()

    def test_distinct_wifi_modules_are_rejected(self):
        other = self.modules / 'kernel/brcmfmac.ko'
        other.parent.mkdir()
        other.write_bytes(self.wifi.read_bytes())
        with self.assertRaisesRegex(SystemExit, 'brcmfmac'):
            self.configure()
        self.assert_original_autoload()

    def test_external_wifi_symlink_is_rejected(self):
        outside = self.root / 'brcmfmac.ko'
        self.wifi.rename(outside)
        self.wifi.symlink_to(outside)
        with self.assertRaisesRegex(SystemExit, 'brcmfmac'):
            self.configure()
        self.assert_original_autoload()

    def test_incompatible_wifi_module_or_bluetooth_firmware_rejected(self):
        self.hcd.write_bytes(b'wrong-revision')
        with self.assertRaisesRegex(SystemExit, 'BCM4362A2'):
            self.configure()
        self.assert_original_autoload()
        self.hcd.write_bytes(b'bluetooth-fixture')
        self.wifi.write_bytes(b'stock module without override')
        with self.assertRaisesRegex(SystemExit, 'alternative_fw_path'):
            self.configure()
        self.assert_original_autoload()

    def test_only_pinned_am6_plus_boot_tree(self):
        boot = self.root / 'boot'
        dtb = boot / 'dtb/amlogic/meson-g12b-ugoos-am6-plus.dtb'
        dtb.parent.mkdir(parents=True)
        dtb.write_bytes(b'am6-plus')
        self.lock['dtb_sha256'] = hashlib.sha256(dtb.read_bytes()).hexdigest()
        active = 'FDT=/dtb/amlogic/' + dtb.name + '\n'
        for invalid in ['#' + active, active + active, active.replace('-plus', '')]:
            (boot / 'uEnv.txt').write_text(invalid)
            with self.assertRaisesRegex(SystemExit, 'exactly one'):
                module.verify_board(boot, self.lock)
        (boot / 'uEnv.txt').write_text('#FDT=unrelated\n' + active)
        module.verify_board(boot, self.lock)
        dtb.write_bytes(b'trial-kernel-dtb')
        with self.assertRaisesRegex(SystemExit, 'checksum'):
            module.verify_board(boot, self.lock)

    def assert_original_autoload(self):
        for name in ['modules.d', 'modules-boot.d']:
            self.assertEqual((self.root / 'etc' / name / 'old-armsr').read_text(), 'old_driver\n')
            self.assertFalse((self.root / 'etc' / f'{name}.armsr-disabled').exists())
        self.depmod.assert_not_called()


if __name__ == '__main__':
    unittest.main()
