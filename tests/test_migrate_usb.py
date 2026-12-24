"""Testy ops/migrate-usb-to-ext4.sh na katalogach tymczasowych.

Żadne polecenie dyskowe nie jest prawdziwe: skrypt działa z PATH, w którym są tylko atrapy i kilka
zwykłych narzędzi (rsync, sed, ...), a wszystkie ścieżki systemowe wskazują na katalog tymczasowy.
„Partycja” to katalog disk/, „zamontowana” znaczy, że usb/ jest dowiązaniem do disk/.

Uruchomienie:  python3 -m unittest discover -s tests
"""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "ops" / "migrate-usb-to-ext4.sh"
UUID = "881AF3301AF319C0"
NEW_UUID = "0f0e0d0c-1111-2222-3333-444455556666"
SHELL = "/bin/dash" if os.path.exists("/bin/dash") else "/bin/sh"
REAL_TOOLS = ["awk", "cat", "cp", "date", "grep", "head", "mkdir", "readlink", "sed"]

STUBS = {
    "id": "echo 0",
    "docker": "",
    "ntfsfix": "",
    "mountpoint": '[ -L "$T/usb" ]',
    "systemctl": 'if [ "$1" = start ]; then /bin/rm -rf "$T/usb"; /bin/ln -s "$T/disk" "$T/usb"; fi',
    "umount": '[ -z "${BUSY:-}" ] || exit 32; [ -L "$T/usb" ] || exit 1; /bin/rm "$T/usb"; /bin/mkdir "$T/usb"',
    "blkid": f"echo {NEW_UUID}",
    "lsblk": """case "$*" in
        *PKNAME*) echo "$T/dev/$DISK_NAME";;
        *-nro\\ MOUNTPOINT*) echo; [ ! -L "$T/usb" ] || echo "$T/usb"; printf '%s\\n' "${OTHER_MOUNTS:-}";;
        *) echo "(lista partycji)";;
    esac""",
    "findmnt": """case "$*" in
        *"SOURCE -M"*) [ -L "$T/usb" ] && echo "${MOUNTED_DEVICE:-$T/dev/${DISK_NAME}2}";;
        *"SOURCE -T"*) echo "${BACKUP_DEVICE:-/dev/nvme0n1p2}";;
        *"TARGET -S"*) [ -n "${ALSO_MOUNTED:-}" ] && echo "$ALSO_MOUNTED";;
    esac""",
    # Prawdziwy mkfs też odmawia na zamontowanej partycji; tu „format” czyści tylko katalog disk/
    "mkfs.ext4": '[ ! -L "$T/usb" ] || exit 1; /bin/rm -rf "$T/disk"; /bin/mkdir -p "$T/disk/lost+found"',
    # Prawdziwy rsync; po kopiowaniu numer DAMAGE_COPY (1 = kopia, 2 = przywracanie) psuje wynik poleceniem DAMAGE
    "rsync": """case "$*" in *" -n "*) [ -z "${COMPARE_ERROR:-}" ] || exit "$COMPARE_ERROR"; COPY=;; *) COPY=1;; esac
        @RSYNC@ || exit
        [ -n "$COPY" ] || exit 0
        echo x >> "$T/copies"
        [ "$(/usr/bin/wc -l < "$T/copies" | /usr/bin/tr -d ' ')" != "${DAMAGE_COPY:-0}" ] || eval "$DAMAGE" """,
}


def real_rsync():
    """Polecenie wywołujące prawdziwego rsync. openrsync z macOS nie zna -A i --info, więc tylko tam je pomijamy."""
    path = shutil.which("rsync")
    if "openrsync" not in subprocess.run([path, "--version"], capture_output=True, text=True).stdout:
        return f'{path} "$@"'
    return (f'[ "$1" != --server ] || exec {path} "$@"  # openrsync wywołuje w ten sposób sam siebie\n'
            '        for a; do shift; case "$a" in -aAH) a=-aH;; --info=*) continue;; esac; set -- "$@" "$a"; done\n'
            f'        {path} "$@"')


class MigrateUsb(unittest.TestCase):
    def setUp(self):
        self.t = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, self.t)
        self.copy = self.t / "kopia"

    def prepare(self, disk="sda"):
        t = self.t
        music = t / "disk" / "Muzyka"
        music.mkdir(parents=True)
        (music / "utwór pierwszy.flac").write_bytes(b"pierwszy" * 1000)
        (music / "drugi.flac").write_bytes(b"drugi" * 1000)
        os.symlink(music / "drugi.flac", t / "disk" / "ostatni")
        self.original = self.content(t / "disk")

        os.symlink(t / "disk", t / "usb")
        (t / "dev").mkdir()
        (t / "dev" / f"{disk}2").touch()
        (t / "by-uuid").mkdir()
        os.symlink(t / "dev" / f"{disk}2", t / "by-uuid" / UUID)
        self.fstab = t / "fstab"
        self.fstab.write_text(f"UUID=aaaa / ext4 defaults 0 1\nUUID={UUID} {t}/usb ntfs3 rw,nofail 0 0\n")

        self.bin = t / "bin"
        self.bin.mkdir()
        for tool in REAL_TOOLS:
            os.symlink(shutil.which(tool), self.bin / tool)
        for name, body in STUBS.items():
            stub = self.bin / name
            stub.write_text(f'#!/bin/sh\necho "{name} $*" >> "$T/log"\n' + body.replace("@RSYNC@", real_rsync()) + "\n")
            stub.chmod(0o755)

        code = SCRIPT.read_text(encoding="utf-8")
        for real, fake in {"/dev/disk/by-uuid": "by-uuid", "/dev/sda2": "dev/sda2",
                           "/etc/fstab": "fstab", "/srv/media/USB": "usb"}.items():
            code = code.replace(real, f"{t}/{fake}")
        commands = "\n".join(line for line in code.replace(str(t), "").splitlines() if not line.startswith("#"))
        self.assertNotRegex(commands, r"(?<![\w>])/(dev/(?!null|sda2|disk)|etc/|srv/)", "została prawdziwa ścieżka")
        (t / "migrate.sh").write_text(code, encoding="utf-8")
        self.disk_name = disk

    def run_script(self, answer=UUID, **env):
        result = subprocess.run(
            [SHELL, str(self.t / "migrate.sh"), str(self.copy)], input=answer + "\n",
            capture_output=True, text=True, encoding="utf-8", timeout=60,
            env={"PATH": str(self.bin), "T": str(self.t), "DISK_NAME": self.disk_name, "LC_ALL": "C.UTF-8", **env})
        self.log = (self.t / "log").read_text(encoding="utf-8").splitlines()
        self.output = result.stdout + result.stderr
        return result.returncode

    @staticmethod
    def content(root):
        return {str(p.relative_to(root)): os.readlink(p) if p.is_symlink() else p.read_bytes()
                for p in root.rglob("*") if p.is_symlink() or p.is_file()}

    def called(self, name):
        return [line for line in self.log if line.split()[0] == name]

    def assert_nothing_erased(self, code):
        self.assertNotEqual(code, 0, self.output)
        self.assertEqual(self.called("mkfs.ext4"), [], self.output)
        self.assertEqual(self.content(self.t / "disk"), self.original)
        self.assertIn(f"UUID={UUID} ", self.fstab.read_text())
        self.assertNotIn("Gotowe", self.output)

    # ── cała migracja ───────────────────────────────────────────────────────
    def test_whole_migration_keeps_the_data(self):
        self.prepare()
        self.assertEqual(self.run_script(), 0, self.output)
        self.assertEqual(self.called("mkfs.ext4"), [f"mkfs.ext4 -L SSD CX400 {self.t}/dev/sda2"])
        names = [line.split()[0] for line in self.log]
        self.assertLess(names.index("umount"), names.index("mkfs.ext4"))
        self.assertEqual(self.content(self.t / "disk"), self.original)
        self.assertEqual(self.content(self.copy), self.original)
        self.assertEqual(self.fstab.read_text().splitlines(), [
            "UUID=aaaa / ext4 defaults 0 1",
            f"UUID={NEW_UUID} {self.t}/usb ext4 defaults,nofail,x-systemd.device-timeout=15s 0 2"])
        self.assertTrue(self.log[-1].startswith("docker start "))

    def test_formats_the_partition_with_the_uuid_even_when_its_name_changed(self):
        self.prepare(disk="sdc")
        self.assertEqual(self.run_script(), 0, self.output)
        self.assertEqual(self.called("mkfs.ext4"), [f"mkfs.ext4 -L SSD CX400 {self.t}/dev/sdc2"])

    # ── porównanie kopii ────────────────────────────────────────────────────
    def test_different_copy_stops_before_formatting(self):
        same_size_and_date = ('f="$T/kopia/Muzyka/drugi.flac"; /bin/cp -p "$f" "$T/wzor"; '
                              'printf X | /bin/dd of="$f" conv=notrunc 2>/dev/null; /usr/bin/touch -r "$T/wzor" "$f"')
        for name, damage in {
            "zmieniona treść": same_size_and_date,
            "brak pliku": '/bin/rm "$T/kopia/Muzyka/drugi.flac"',
            "plik tylko w kopii": 'echo x > "$T/kopia/obcy.txt"',
        }.items():
            with self.subTest(name):
                self.setUp()
                self.prepare()
                code = self.run_script(DAMAGE_COPY="1", DAMAGE=damage)
                self.assert_nothing_erased(code)
                self.assertRegex(self.output, "drugi.flac|obcy.txt")

    def test_rsync_error_while_comparing_stops_before_formatting(self):
        self.prepare()
        self.assert_nothing_erased(self.run_script(COMPARE_ERROR="23"))

    def test_different_restored_data_is_an_error_and_keeps_containers_stopped(self):
        self.prepare()
        code = self.run_script(DAMAGE_COPY="2", DAMAGE='/bin/rm "$T/disk/Muzyka/drugi.flac"')
        self.assertNotEqual(code, 0)
        self.assertIn("drugi.flac", self.output)
        self.assertIn(str(self.copy), self.output.splitlines()[-1])
        self.assertEqual([line for line in self.called("docker") if " start " in line], [])
        self.assertEqual(self.content(self.copy), self.original)

    # ── wybór partycji i potwierdzenie ──────────────────────────────────────
    def test_only_the_retyped_uuid_confirms(self):
        for answer in ["", "TAK", "tak", UUID[:-1], UUID + "1"]:
            with self.subTest(answer):
                self.setUp()
                self.prepare()
                self.assert_nothing_erased(self.run_script(answer=answer))
                self.assertEqual(self.called("umount"), [])

    def test_system_disk_is_refused_before_anything_starts(self):
        for mounts in ["/", "/boot/efi", "[SWAP]"]:
            with self.subTest(mounts):
                self.setUp()
                self.prepare()
                self.assert_nothing_erased(self.run_script(OTHER_MOUNTS=mounts))
                self.assertIn(mounts, self.output)
                self.assertEqual(self.called("docker") + self.called("rsync"), [])

    def test_missing_partition_is_refused(self):
        self.prepare()
        (self.t / "by-uuid" / UUID).unlink()
        self.assert_nothing_erased(self.run_script())
        self.assertIn(UUID, self.output)

    def test_other_disk_in_the_mount_point_is_refused(self):
        self.prepare()
        self.assert_nothing_erased(self.run_script(MOUNTED_DEVICE="/dev/sdx1"))
        self.assertEqual(self.called("rsync"), [])

    def test_backup_on_the_formatted_disk_is_refused(self):
        self.prepare()
        self.assert_nothing_erased(self.run_script(BACKUP_DEVICE=f"{self.t}/dev/sda2"))
        self.assertEqual(self.called("rsync"), [])

    def test_missing_fstab_line_is_found_before_formatting(self):
        self.prepare()
        self.fstab.write_text("UUID=aaaa / ext4 defaults 0 1\n")
        code = self.run_script()
        self.assertNotEqual(code, 0)
        self.assertEqual(self.called("mkfs.ext4"), [])

    # ── odmontowanie ────────────────────────────────────────────────────────
    def test_busy_disk_is_not_formatted(self):
        self.prepare()
        self.assert_nothing_erased(self.run_script(BUSY="1"))
        self.assertEqual(len(self.called("umount")), 1)

    def test_partition_mounted_somewhere_else_is_not_formatted(self):
        self.prepare()
        self.assert_nothing_erased(self.run_script(ALSO_MOUNTED="/media/inny"))
        self.assertIn("/media/inny", self.output)


if __name__ == "__main__":
    unittest.main()
