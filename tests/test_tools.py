import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from core.exceptions import ToolError
from core.permissions import Permissions
from core.tool_registry import ToolRegistry
from environment.detection import Environment
from environment.applications import system_config
from tools.desktop import desktop_tools, launch, validate_url
from tools.terminal import prepare_command, run_command, terminal_tool


class ToolsTest(unittest.TestCase):
    def test_downloads_alias_uses_existing_xdg_directory(self):
        from environment.user_dirs import desktop_directory

        with TemporaryDirectory() as folder:
            target = Path(folder)
            with patch("environment.user_dirs.subprocess.run", return_value=Mock(stdout=str(target) + "\n")):
                for alias in ("@downloads", "Downloads", "downloads", "~/downloads"):
                    self.assertEqual(desktop_directory(alias), target)
            for path, state in ((str(target / "missing"), "caminho_inexistente"), ("", "caminho_invalido")):
                with self.assertRaises(ToolError) as exc:
                    desktop_directory(path)
                self.assertEqual(exc.exception.state, state)

    def test_urls(self):
        for url in ("https://example.org/a?b=c", "http://localhost:8080", "https://[::1]/"):
            self.assertEqual(validate_url(url), url)
        for url in ("file:///tmp", "https:///x", "http://x:bad", "https://user:secret@example.org", "https://ex ample.org",
                    "https://-a.org", "https://example.org/%zz", "http://[::1", "https://example.org/\x1b"):
            with self.subTest(url=url), self.assertRaises(ToolError):
                validate_url(url)

    @patch("tools.desktop.launch")
    def test_denies_unknown_app_and_args(self, launch_mock):
        registry = ToolRegistry()
        registry.register(desktop_tools(Environment(system_config({"applications": {"file_manager": "/bin/true"}})))[0])
        for args in ({"app": "bash"}, {"app": "file_manager", "args": ["-x"]}):
            with self.assertRaises(ToolError):
                registry.execute("abrir_aplicativo", args, {"abrir_aplicativo"}, Permissions({}, Mock()))
        launch_mock.assert_not_called()

    @patch("tools.desktop.launch", return_value={"ok": True})
    def test_file_manager_defaults_to_home_and_other_roles_reject_paths(self, launch_mock):
        registry = ToolRegistry()
        registry.register(desktop_tools(Environment(system_config({"applications": {"file_manager": "/bin/true", "text_editor": "/bin/true"}})))[0])
        permissions = Permissions({}, Mock())
        allowed = {"abrir_aplicativo"}
        registry.execute("abrir_aplicativo", {"app": "file_manager"}, allowed, permissions)
        launch_mock.assert_called_once_with(argv=("/bin/true", str(Path.home().resolve())), purpose="file_manager")
        with self.assertRaisesRegex(ToolError, "reservado"):
            registry.execute("abrir_aplicativo", {"app": "text_editor", "path": "~"}, allowed, permissions)
        launch_mock.assert_called_once()

    @patch("tools.desktop.Thread")
    @patch("tools.desktop.subprocess.Popen")
    def test_launch_returns_while_application_runs(self, popen, thread):
        popen.return_value.wait.side_effect = subprocess.TimeoutExpired("fixture", 0.25)
        self.assertTrue(launch(("/usr/bin/fixture",))["ok"])
        popen.return_value.wait.assert_called_once_with(timeout=0.25)
        thread.return_value.start.assert_called_once()

    def test_command_rejects_unapproved_options(self):
        for argv in (["sudo", "uname"], ["uname", "-a; rm"], ["cat", "/etc/shadow"], ["sh", "-c", "uname"]):
            with self.subTest(argv=argv), self.assertRaises(ToolError):
                prepare_command({"argv": argv, "cwd": "~"})

    @patch("tools.terminal.executable", return_value="/usr/bin/uname")
    @patch("tools.terminal.run_command")
    def test_confirmation_uses_exact_command_and_cwd(self, run, _executable):
        run.return_value = {"ok": True}
        registry = ToolRegistry()
        registry.register(terminal_tool(3, 512))
        confirm = Mock(return_value=False)
        args = {"argv": ["uname", "-a"], "cwd": "~"}
        expected = {"argv": ["/usr/bin/uname", "-a"], "cwd": str(Path.home().resolve())}
        permissions = Permissions({}, confirm)
        with self.assertRaisesRegex(ToolError, "recusada"):
            registry.execute("executar_comando", args, {"executar_comando"}, permissions)
        confirm.assert_called_once_with("executar_comando", expected)
        run.assert_not_called()
        confirm.return_value = True
        registry.execute("executar_comando", args, {"executar_comando"}, permissions)
        run.assert_called_once_with(**expected, timeout=3, output_limit=512)

    def test_timeout_and_output_limits(self):
        timed = run_command([sys.executable, "-c", "import time; time.sleep(10)"], "/", 0.1, 100)
        self.assertTrue(timed["timeout"])
        self.assertFalse(timed["ok"])
        result = run_command([sys.executable, "-c", "import sys; print('x'*10000); print('err', file=sys.stderr); sys.exit(3)"], "/", 2, 10)
        self.assertEqual(result["returncode"], 3)
        self.assertEqual(result["stderr"], "err\n")
        self.assertEqual(len(result["stdout"]), 10)
        self.assertTrue(result["truncated"])
