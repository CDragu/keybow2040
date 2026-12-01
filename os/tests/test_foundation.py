"""Checks for the unfinished ARMv6 Buildroot starting configuration."""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]


class FoundationTests(unittest.TestCase):
    def test_target_and_ram_root(self):
        config = (ROOT / "configs/keybow_pi0w_defconfig").read_text()
        for option in ("BR2_arm=y", "BR2_arm1176jzf_s=y",
                       'BR2_LINUX_KERNEL_DEFCONFIG="bcmrpi"',
                       'BR2_LINUX_KERNEL_INTREE_DTS_NAME="broadcom/bcm2708-rpi-zero-w"',
                       "BR2_TARGET_ROOTFS_CPIO=y", "BR2_TARGET_ROOTFS_CPIO_GZIP=y"):
            self.assertIn(option, config)
        self.assertNotIn("BR2_TARGET_ROOTFS_EXT2=y", config)

    def test_pinned_sources_and_network_dependencies(self):
        config = (ROOT / "configs/keybow_pi0w_defconfig").read_text()
        for option in ("BR2_DOWNLOAD_FORCE_CHECK_HASHES=y", "BR2_PACKAGE_PYTHON3=y",
                       "BR2_PACKAGE_LINUX_FIRMWARE_BRCM_BCM43XXX=y",
                       "BR2_PACKAGE_WPA_SUPPLICANT_NL80211=y"):
            self.assertIn(option, config)
        build = (ROOT / "scripts/build.sh").read_text()
        self.assertIn("a6758069c24166b757580af1ea30d3304d9fd5d1", build)
        self.assertIn('status --porcelain', build)

    def test_boot_templates_use_ram_root_and_spi(self):
        config = (ROOT / "boot/config.txt").read_text()
        cmdline = (ROOT / "boot/cmdline.txt").read_text()
        self.assertIn("initramfs rootfs.cpio.gz followkernel", config)
        self.assertIn("dtparam=spi=on", config)
        self.assertIn("rdinit=/sbin/init", cmdline)
        self.assertNotIn("root=/dev/mmc", cmdline)


if __name__ == "__main__":
    unittest.main()
