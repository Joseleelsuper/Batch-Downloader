"""Comprueba la generación de entornos sin tocar los de la copia de trabajo."""
import base64
import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts import init_env


def settings(path: Path) -> dict[str, str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


class InitEnvTest(unittest.TestCase):
    def checkout(self) -> Path:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        for relative in init_env.SERVICES:
            (root / relative).parent.mkdir(parents=True, exist_ok=True)
        return root

    def initialize(self, root: Path) -> str:
        with contextlib.redirect_stdout(io.StringIO()) as output:
            init_env.initialize(root)
        return output.getvalue()

    def test_per_installation_credentials_and_fixed_defaults(self) -> None:
        first, second = self.checkout(), self.checkout()
        output = self.initialize(first)
        self.initialize(second)
        a, b = settings(first / ".env"), settings(second / ".env")
        self.assertEqual(len(list(first.rglob(".env"))), 8)
        varying = init_env.USERS + init_env.PASSWORDS + init_env.TOKENS
        self.assertEqual({key for key in a if a[key] != b[key]}, set(varying))
        self.assertEqual(len({a[key] for key in varying}), len(varying))
        for key in varying:
            self.assertTrue(a[key] and a[key] not in output, key)
        for key in init_env.USERS:
            self.assertTrue(a[key].replace("_", "").isalnum(), key)
            self.assertLessEqual(len(a[key]), 20)
        for key in init_env.TOKENS:
            self.assertEqual(len(base64.b64decode(a[key], validate=True)), 32)
        for key in ("CORE_API_ADMIN_PASSWORD", "RESEND_API_KEY", "SCRAPER_LLM_OPENAI_API_KEY"):
            self.assertFalse(a[key], key)
        self.assertEqual("batch_downloader", a["MYSQL_DATABASE"])
        self.assertEqual("batch_downloader_semantic", a["POSTGRES_DB"])
        self.assertEqual("zips", a["MINIO_ZIP_BUCKET"])
        self.assertEqual("3000", a["WEBAPP_HOST_PORT"])
        self.assertEqual("main", a["GHCR_IMAGE_TAG"])
        for relative in init_env.SERVICES:
            for key, value in settings(first / relative).items():
                if key != "VITE_API_BASE_URL":
                    self.assertTrue(a[init_env.GLOBAL_NAMES.get(key, key)] == value, key)
        if os.name == "posix":
            self.assertEqual((first / ".env").stat().st_mode & 0o077, 0)

    def test_second_run_and_partial_installation_leave_existing_files_intact(self) -> None:
        root = self.checkout()
        self.initialize(root)
        files = {path: path.read_bytes() for path in root.rglob(".env")}
        self.assertEqual("", self.initialize(root))
        inbox = root / init_env.NOTIFICATIONS
        inbox.unlink()
        self.initialize(root)
        for path, data in files.items():
            self.assertTrue(path.read_bytes() == data, path.name)

    def test_missing_root_reuses_configured_user_and_internal_alias(self) -> None:
        root = self.checkout()
        generated = init_env.global_settings(root)
        inbox = root / init_env.NOTIFICATIONS
        inbox.write_text(f"{init_env.INBOX_USER}={generated[init_env.INBOX_USER]}\n")
        scraper = root / "api/scraper/.env"
        original = f"SCRAPER_DATABASE_USERNAME={generated['MYSQL_USER']}\n"
        scraper.write_text(original)
        self.initialize(root)
        current = settings(root / ".env")
        for key in (init_env.INBOX_USER, "MYSQL_USER"):
            self.assertTrue(current[key] == generated[key], key)
        self.assertTrue(scraper.read_text() == original)

    def test_inconsistent_credentials_do_not_create_a_new_root(self) -> None:
        root = self.checkout()
        users = [init_env.global_settings(root)["MYSQL_USER"] for _ in range(2)]
        for directory, user in zip(("services/core-api", "api/scraper"), users):
            (root / directory / ".env").write_text(f"MYSQL_USER={user}\n")
        with self.assertRaisesRegex(ValueError, "MYSQL_USER"):
            self.initialize(root)
        self.assertFalse((root / ".env").exists())

    def test_existing_link_is_not_replaced_or_followed_for_writing(self) -> None:
        root = self.checkout()
        target = root / "missing"
        path = root / "services/core-api/.env"
        try:
            path.symlink_to(target)
        except OSError:
            self.skipTest("No hay permiso para crear enlaces simbólicos.")
        self.initialize(root)
        self.assertTrue(path.is_symlink())
        self.assertFalse(target.exists())

    def test_tagged_checkout_selects_published_image(self) -> None:
        root = self.checkout()

        def git(*args: str) -> str:
            return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

        git("init", "--quiet")
        git("-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
            "commit", "--allow-empty", "--no-gpg-sign", "-m", "test")
        self.assertEqual("main", init_env.image_tag(root))
        git("tag", "v1.2.3")
        self.initialize(root)
        self.assertEqual("sha-" + git("rev-parse", "HEAD"), settings(root / ".env")["GHCR_IMAGE_TAG"])

    def test_entry_points_share_defaults(self) -> None:
        pwsh = shutil.which("pwsh")
        shell = shutil.which("sh")
        if os.name == "nt" and not shell:
            shell = shutil.which("sh", path=r"C:\Program Files\Git\bin")
        if not (pwsh and shell):
            self.skipTest("Esta comprobación requiere PowerShell y sh.")
        installations = []
        for executable, *args in ((pwsh, "-NoProfile", "-File", "init-env.ps1"), (shell, "init-env.sh")):
            root = self.checkout()
            scripts = root / "scripts"
            scripts.mkdir()
            for name in ("init_env.py", args[-1]):
                shutil.copyfile(init_env.ROOT / "scripts" / name, scripts / name)
            subprocess.run([executable, *args], cwd=scripts, check=True, capture_output=True)
            installations.append(root)
        for relative in (".env", *init_env.SERVICES):
            first, second = [settings(root / relative) for root in installations]
            self.assertEqual(first.keys(), second.keys())
            for key in first:
                random = key in init_env.USERS + init_env.PASSWORDS + init_env.TOKENS
                self.assertEqual(first[key] != second[key], random, key)
