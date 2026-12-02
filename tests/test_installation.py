import io
import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from core.configuration import Configuration
from core.installation import update_json
from core.paths import RuntimePaths
from core.snapshots import backup, migrate, restore
from interfaces.setup import setup
from storage.database import Database
from storage.memory_repository import MemoryRepository
from storage.session_repository import SessionRepository


class InstallationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="assistente teste ")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.paths = self.installed("stable")
        self.output = io.StringIO()
        self.enterContext(redirect_stdout(self.output))

    def installed(self, name):
        root = self.root / name
        return RuntimePaths("installed", root / "config", root / "data", root / "state", root / "cache")

    def test_xdg_empty_and_relative_defaults_with_explicit_override(self):
        from argparse import Namespace
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": "", "XDG_DATA_HOME": "relative",
                                     "XDG_STATE_HOME": str(self.root / "state with spaces")}, clear=True):
            paths = RuntimePaths.select("installed", Namespace(cache_dir=str(self.root / "cache")))
        self.assertEqual(paths.config, Path.home() / ".config/assistente-ia")
        self.assertEqual(paths.data, Path.home() / ".local/share/assistente-ia")
        self.assertEqual(paths.state, self.root / "state with spaces/assistente-ia")
        self.assertEqual(paths.cache, self.root / "cache")
        self.assertFalse(paths.cache.exists())

    def test_fresh_setup_and_repeat_cancel(self):
        with patch("builtins.input", return_value=""):
            self.assertEqual(setup(self.paths), 1)
        self.assertFalse(self.paths.config.exists())
        self.assertEqual(setup(self.paths, non_interactive=True), 0)
        config = Configuration(self.paths)
        self.assertEqual(config.schema, 1)
        self.assertIsNone(config.model_for(config.agents[config.default], optional=True))
        self.assertFalse(self.paths.data.exists())
        self.assertFalse(self.paths.state.exists())
        self.assertEqual(self.paths.config.stat().st_mode & 0o777, 0o700)
        with self.assertRaisesRegex(ValueError, "existente"):
            setup(self.paths, non_interactive=True)

    def test_guided_setup_can_disable_skill_without_changing_permissions(self):
        choices = iter(["depois", "", "", "s", "", "", "não", "", "sim", "", "", "", "", "s"])
        with patch("builtins.input", side_effect=lambda _: next(choices)):
            self.assertEqual(setup(self.paths), 0)
        config = Configuration(self.paths)
        self.assertFalse(config.skill_enabled("internet"))
        self.assertTrue(config.skill_enabled("documents"))
        self.assertIn('"execute": "ask"', config.permission_path.read_text())

    def test_schema_upgrade_keeps_personal_preferences_and_backup(self):
        setup(self.paths, non_interactive=True)
        config = self.paths.config
        settings = Configuration(self.paths).settings
        settings.pop("schema_version")
        update_json(config, "settings", settings)
        update_json(config, "system", {"applications": {"calculator": "disabled"}})
        extra = config / "local.txt"
        extra.write_text("preferência")
        update_json(config, "models", {"roles": {"default": "local/modelo"}})
        update_json(config, "providers", {"default": "local", "providers": {
            "local": {"type": "ollama", "endpoint": "http://127.0.0.1:11434"}}})
        policy = config / "permissions.json"
        previous_policy = policy.read_bytes()
        with patch("builtins.input", side_effect=lambda prompt: "s" if prompt.startswith("Aplicar a configuração") else ""):
            self.assertEqual(setup(self.paths), 0)
        candidate = Configuration(self.paths)
        self.assertEqual(candidate.schema, 1)
        self.assertEqual(candidate.models.role("default").identity, "local/modelo")
        self.assertEqual(candidate.system["applications"]["calculator"], "disabled")
        self.assertEqual(policy.read_bytes(), previous_policy)
        self.assertEqual(extra.read_text(), "preferência")
        previous, = (self.paths.state / "backups").iterdir()
        self.assertNotIn("schema_version", json.loads((previous / "settings.json").read_text()))
        self.assertEqual((previous / extra.name).read_text(), "preferência")

    def test_failed_application_preserves_previous_tree(self):
        setup(self.paths, non_interactive=True)
        settings = self.paths.config / "settings.json"
        before = settings.read_bytes()
        from core.installation import rename

        def fail_exchange(source, target, *, exchange=False):
            if exchange:
                raise OSError("falha simulada de publicação")
            return rename(source, target)

        with patch("builtins.input", side_effect=lambda prompt: "s" if prompt.startswith("Aplicar a configuração") else ""), patch("core.installation.rename", side_effect=fail_exchange):
            with self.assertRaisesRegex(OSError, "falha simulada"):
                setup(self.paths)
        self.assertEqual(settings.read_bytes(), before)
        self.assertEqual(len(list((self.paths.state / "backups").iterdir())), 1)

    def test_incompatible_schema_fails_before_writing(self):
        setup(self.paths, non_interactive=True)
        settings = self.paths.config / "settings.json"
        data = json.loads(settings.read_bytes())
        update_json(self.paths.config, "settings", data | {"schema_version": 99})
        before = settings.read_bytes()
        with self.assertRaisesRegex(ValueError, "esquema incompatível"):
            setup(self.paths)
        self.assertEqual(settings.read_bytes(), before)
        self.assertFalse(self.paths.state.exists())

    def test_setup_configures_browser_without_persistent_consent(self):
        def answers(prompt):
            if prompt.startswith("Navegador"):
                return "chromium"
            if prompt.startswith("Aplicar a configuração"):
                return "s"
            return ""

        with patch("builtins.input", side_effect=answers):
            self.assertEqual(setup(self.paths), 0)
        config = Configuration(self.paths)
        self.assertTrue(config.skill_enabled("browser"))
        self.assertFalse(config.internet["enabled"])
        self.assertFalse(config.internet["accept_native_network_risk"])

    def test_backup_restore_and_reject_tampering_or_links(self):
        setup(self.paths, non_interactive=True)
        database = Database(self.paths.database({}))
        with database.connect(write=True) as writer:
            writer.execute("CREATE TABLE fixture (value TEXT)")
            writer.execute("INSERT INTO fixture VALUES ('síntese')")
        snapshot = backup(self.paths)
        target = self.installed("restored")
        restore(snapshot, target, confirm=lambda _: True)
        with closing(sqlite3.connect(target.database({}))) as reader:
            self.assertEqual(reader.execute("SELECT value FROM fixture").fetchall(), [("síntese",)])
        self.assertEqual(target.database({}).stat().st_mode & 0o777, 0o600)
        with self.assertRaisesRegex(ValueError, "destinos novos"):
            restore(snapshot, target, confirm=lambda _: True)
        extra = snapshot / "contorno"
        extra.symlink_to(self.paths.config)
        with self.assertRaisesRegex(ValueError, "Link simbólico"):
            restore(snapshot, self.installed("symlink"), confirm=lambda _: True)
        extra.unlink()
        (snapshot / "config/system.json").write_text('{"alterado": true}')
        with self.assertRaisesRegex(ValueError, "Integridade"):
            restore(snapshot, self.installed("tampered"), confirm=lambda _: True)

    def test_development_migration_copies_database_and_selected_artifacts(self):
        source = RuntimePaths.select("development", root=self.root / "source")
        setup(source, non_interactive=True)
        original = Database(source.database({}))
        session = SessionRepository(original, "personal").create("local/modelo")
        memory = MemoryRepository(original, "personal").save("preferência", "editor", "editor de teste", 1, (None, None))
        downloads = source.data / "downloads"
        downloads.mkdir()
        (downloads / "public.txt").write_text("arquivo de teste")
        target = self.installed("migrated")
        migrate(source, target, confirm=self.fail, dry_run=True, selected=["downloads"])
        self.assertFalse(target.config.exists())
        migrate(source, target, confirm=lambda _: True, dry_run=False, selected=["downloads"])
        self.assertTrue(original.path.is_file())
        self.assertTrue(target.database({}).is_file())
        migrated = Database(target.database({}), readonly=True)
        self.assertEqual(SessionRepository(migrated, "personal").get(session["id"])["model"], "local/modelo")
        self.assertEqual(MemoryRepository(migrated, "personal").find(memory["id"])["content"], "editor de teste")
        self.assertEqual((target.data / "downloads/public.txt").read_text(), "arquivo de teste")
        self.assertEqual((downloads / "public.txt").read_text(), "arquivo de teste")
