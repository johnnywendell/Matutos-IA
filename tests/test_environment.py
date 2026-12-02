from core.version import version
import contextlib
import io
import os
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

from core.exceptions import ToolError
from core.inference import ChatResponse
from core.permissions import Permissions
from core.tool_registry import ToolRegistry
from environment.applications import Applications, system_config
from environment.detection import Environment, os_release, session
from environment.hardware import cgroup_limits, convert_bytes, cpu_static, gpu_devices, memory
from harness_fixture import read_config
from harness_fixture import build_cli
from tools.desktop import desktop_tools, launch
from tools.system import system_tool


def write(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value)
    return path


class EnvironmentTest(unittest.TestCase):
    def test_distribution_release_and_fallback(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for identity, family in (("arch", ""), ("ubuntu", "debian"), ("debian", ""), ("fedora", ""),
                                     ("opensuse-tumbleweed", "opensuse suse"), ("alpine", ""), ("custom", "parent extra")):
                with self.subTest(identity=identity):
                    release = write(root, "usr/lib/os-release", f'ID={identity}\nID_LIKE="{family}"\nPRETTY_NAME="Example Linux"\nVERSION_ID=1\n')
                    self.assertEqual(os_release(root / "etc/os-release", release),
                                     {"nome": "Example Linux", "id": identity, "familias": family.split(), "versao": "1"})

    def test_desktop_protocol_and_access_are_independent(self):
        for desktop in ("KDE", "GNOME", "XFCE", "compositor desconhecido"):
            for protocol in ("wayland", "x11"):
                with self.subTest(desktop=desktop, protocol=protocol), patch("environment.detection.socket.socket"):
                    env = {"XDG_CURRENT_DESKTOP": desktop, "XDG_SESSION_TYPE": protocol}
                    env.update({"WAYLAND_DISPLAY": "/tmp/test-wayland"} if protocol == "wayland" else {"DISPLAY": ":2"})
                    result = session(env, Mock(return_value="X11 verificado"))
                    self.assertEqual((result["desktop"], result["protocolo_acessivel"]), (desktop, protocol))
        self.assertEqual(session({"SSH_CONNECTION": "fixture"}, Mock())["estado"], "sem_interface")
        self.assertTrue(session({"SSH_CONNECTION": "fixture"}, Mock())["remota"])
        self.assertIsNone(session({"DISPLAY": ":1"}, Mock(return_value=None))["protocolo_acessivel"])
        with patch("environment.detection.socket.socket", side_effect=PermissionError):
            self.assertEqual(session({"WAYLAND_DISPLAY": "/tmp/test-wayland"}, Mock())["estado"], "inacessivel")

    def test_arm64_affinity_and_memory_cgroup_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            proc = root / "proc"
            cg = root / "sys/fs/cgroup"
            write(proc, "cpuinfo", "processor: 7\nCPU implementer: 0x41\nFeatures: fp asimd\n")
            write(proc, "meminfo", "MemTotal: 8192 kB\nMemFree: 1024 kB\nMemAvailable: 4096 kB\nSwapTotal: 0 kB\n")
            write(proc, "self/cgroup", "0::/example/leaf\n")
            write(cg, "example/leaf/memory.max", "max")
            write(cg, "example/memory.max", "2097152")
            write(cg, "example/memory.current", "1048576")
            write(cg, "example/cpu.max", "150000 100000")
            with patch("environment.hardware.platform.machine", return_value="aarch64"), patch(
                    "environment.hardware.os.sched_getaffinity", return_value={7}):
                cpu = cpu_static(Mock(return_value="Model name: ARM fixture\n"), proc, root)
            self.assertEqual((cpu["arquitetura"], cpu["logicos_afinidade"], cpu["recursos"]), ("aarch64", 1, ["fp", "asimd"]))
            limits = cgroup_limits(proc, cg)
            self.assertEqual(limits["cpu_quota"], 1.5)
            ram = memory(limits, proc)
            self.assertEqual((ram["total_visivel"], ram["usado_visivel"], ram["limite_cgroup"], ram["uso_cgroup"]),
                             (8388608, 4194304, 2097152, 1048576))
            self.assertEqual(ram["percentual_visivel"], 50)
            self.assertEqual(ram["origem"], "proc/meminfo")

    def test_system_schema_and_memory_conversion(self):
        raw = 5_796_188_160
        self.assertEqual((convert_bytes(raw), convert_bytes(raw, "gb")), (5.40, 5.80))
        env = Mock()
        env.hardware.return_value = {"gpu": []}
        registry = ToolRegistry()
        tool = system_tool(env)
        registry.register(tool)
        allowed = {tool.name}
        perms = Permissions({})
        self.assertEqual(registry.definitions(allowed)[0]["parameters"]["required"], ["section"])
        for args in ({}, {"section": "vram"}, {"section": 5}):
            with self.assertRaises(ToolError):
                registry.execute(tool.name, args, allowed, perms)
        env.hardware.assert_not_called()
        self.assertEqual(registry.execute(tool.name, {"section": "gpu"}, allowed, perms), {"categoria": "gpu", "gpu": []})
        env.hardware.assert_called_once_with(component="gpu")

    def test_desktop_submission_does_not_verify_window(self):
        with patch("tools.desktop.subprocess.Popen") as start:
            start.return_value.wait.return_value = 0
            outcome = launch(("fixture",))
        self.assertTrue(outcome["ok"])
        self.assertEqual(outcome["estado"], "solicitacao_enviada")
        self.assertFalse(outcome["janela_verificada"])

    def test_gpu_multiple_devices_and_missing_metrics(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            absent = Mock(return_value=None)
            self.assertEqual(gpu_devices(absent, root), [])
            addresses = {"NVIDIA": "0000:01:00.0", "AMD": "0000:02:00.0", "Intel": "0000:03:00.0"}
            for (vendor, address), identifier in zip(addresses.items(), ("10de", "1002", "8086")):
                path = root / "bus/pci/devices" / address
                write(path, "class", "0x030000")
                write(path, "vendor", f"0x{identifier}")
                write(path, "device", "0x1234")
                if vendor == "AMD":
                    write(path, "mem_info_vram_total", "4194304")
                    write(path, "hwmon/hwmon1/temp1_input", "48000")
            partial = {gpu["fabricante"]: gpu for gpu in gpu_devices(absent, root)}
            self.assertEqual(set(partial), set(addresses))
            self.assertIsNone(partial["Intel"]["memoria_dedicada_bytes"])
            self.assertIsNone(partial["AMD"]["memoria_compartilhada_bytes"])
            self.assertEqual(partial["AMD"]["metricas"]["temperatura_c"], 48)
            output = "00000000:01:00.0, Fixture, 4096, 1024, 3072, 92, 8, 40, 5.2\n"
            devices = gpu_devices(lambda argv: output if argv[0] == "nvidia-smi" else None, root)
            self.assertEqual(len(devices), 3)
            nvidia = next(item for item in devices if item["fabricante"] == "NVIDIA")
            self.assertEqual(nvidia["memoria_dedicada_bytes"], 4096 * 2**20)
            self.assertIsNone(nvidia["aceleracao_do_provedor"])
            self.assertEqual(nvidia["vram"]["ocupacao_percentual"], 25)
            self.assertEqual(nvidia["vram"]["utilizada_gib"], 1)
            self.assertEqual(nvidia["metricas"]["utilizacao_gpu_percentual"], 92)
            self.assertEqual(nvidia["metricas"]["atividade_controlador_memoria_percentual"], 8)
            self.assertIsNone(partial["Intel"]["vram"]["ocupacao_percentual"])

    def test_catalog_preference_cache_and_fallback(self):
        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"XDG_DATA_HOME": "/nonexistent"}):
            root = Path(directory)
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(root), "XDG_DATA_DIRS": "/nonexistent"}):
                apps = Applications({"terminal": "disabled", "text_editor": "missing-tool-fixture"}, Mock(return_value=None))
                self.assertEqual(apps.catalog(), {})
                record = write(root, "applications/example.desktop", "[Desktop Entry]\nType=Application\nName=Fixture\n"
                               "Exec=example %F\nCategories=Calculator;\n")
                write(root, "applications/hidden.desktop", "[Desktop Entry]\nType=Application\nExec=example\nHidden=true\n")
                self.assertEqual(apps.catalog(), {})
                apps.refresh()
                with patch("environment.applications.shutil.which", side_effect=lambda name, **_: "/usr/bin/gio" if name == "gio" else None):
                    self.assertEqual(apps.resolve("calculator"), (("/usr/bin/gio", "launch", str(record)), "aplicativo detectado"))
                    self.assertIn("indisponível", apps.resolve("text_editor")[1])
                    self.assertEqual(apps.resolve("terminal"), ((), "desabilitado"))
                    self.assertNotIn("hidden.desktop", apps.catalog())
                with self.assertRaises(ValueError):
                    system_config({"applications": {"terminal": "echo hello"}})

    def test_desktop_executes_fixture_and_requires_file_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            log = root / "argv"
            executable = write(root, "launcher", "#!/bin/sh\nprintf '%s\\n' \"$@\" >> " + str(log) + "\n")
            executable.chmod(0o700)
            document = write(root, "note.txt", "fixture")
            env = Environment(system_config({"applications": {key: str(executable) for key in
                              ("file_manager", "text_editor", "terminal", "browser")}}))
            env.command = Mock(return_value="text/plain")
            registry = ToolRegistry()
            for tool in desktop_tools(env):
                registry.register(tool)
            allowed = {"abrir_aplicativo", "abrir_pasta", "abrir_arquivo", "abrir_site"}
            confirm = Mock(return_value=False)
            permissions = Permissions({}, confirm)
            with self.assertRaisesRegex(ToolError, "recusada"):
                registry.execute("abrir_arquivo", {"path": str(document)}, allowed, permissions)
            with self.assertRaisesRegex(ToolError, "proibida"):
                registry.execute("abrir_aplicativo", {"app": "file_manager", "path": str(root)}, allowed,
                                 Permissions({"abrir_pasta": "deny"}, confirm))
            self.assertFalse(log.exists())
            env.command.assert_not_called()
            confirm.return_value = True
            operations = (("abrir_pasta", {"path": str(root)}), ("abrir_aplicativo", {"app": "text_editor"}),
                          ("abrir_aplicativo", {"app": "terminal"}), ("abrir_arquivo", {"path": str(document)}),
                          ("abrir_site", {"url": "https://example.org/"}))
            for name, args in operations:
                with self.subTest(name=name, args=args):
                    result = registry.execute(name, args, allowed, permissions)
                    self.assertTrue(result["ok"])
                    self.assertIn("Solicitação", result["status"])
            self.assertEqual(log.read_text().splitlines(), [str(root), "", "", str(document), "https://example.org/"])
            with self.assertRaises(ToolError):
                registry.execute("abrir_site", {"url": "--new-window"}, allowed, permissions)

    def test_headless_profiles_have_semantic_tools_and_independent_web(self):
        options = Namespace(temporary=True, read_memories=False, model=None, resume=None)
        with patch("environment.detection.session", return_value={"estado": "sem_interface"}), patch(
                "environment.detection.Environment.command", return_value=None), patch("core.runtime.browser_availability", return_value=(False, "ausente")):
            cli = build_cli(options)
            self.assertEqual(cli.environment.audio()["entrada"], None)
            for alias in ("9b", "14b"):
                with self.subTest(alias=alias):
                    cli.change_model(alias)
                    definitions = {item["name"] for item in cli.agent.registry.definitions(cli.agent.allowed)}
                    self.assertTrue({"obter_informacoes_sistema", "ler_pagina", "pesquisar_web"} <= definitions)
                    self.assertFalse({"abrir_pasta", "navegador"} & definitions)
                    model = cli.model()
                    cli.agent.client = Mock()
                    cli.agent.client.context_window.return_value = model.context_size
                    cli.agent.client.tools_enabled.return_value = True
                    cli.agent.client.chat.return_value = ChatResponse({"role": "assistant", "content": "Resposta sintética."}, {})
                    self.assertEqual(cli.response("Olá"), "Resposta sintética.")
            with contextlib.redirect_stdout(io.StringIO()) as output:
                cli.command("/doctor")
                cli.command("/system refresh")
                cli.command("/config validate")
            self.assertIn('"sem_interface"', output.getvalue())
            self.assertIn(f'"harness": "{version()}"', output.getvalue())

    def test_missing_optional_tools_do_not_block_linux_information(self):
        env = Environment(system_config({}))
        with patch("environment.detection.probe", return_value=None), patch("shutil.which", return_value=None):
            self.assertEqual(env.info()["sistema"], "Linux")
            self.assertGreater(env.hardware(component="ram")["ram"]["total_visivel"], 0)
            self.assertEqual(env.apps.opener(), ())
            self.assertEqual(env.packages(), {})
            self.assertIsNone(env.audio()["entrada"])
            self.assertIsNone(env.audio()["saida"])

    def test_config_reload_and_disabled_operations(self):
        options = Namespace(temporary=True, read_memories=False, model=None, resume=None)
        changes = {}
        def read_config_with_changes(path):
            data = read_config(path)
            if path == "config/system.json":
                data["applications"].update(changes)
            return data
        with patch("core.runtime.read_config", side_effect=read_config_with_changes), patch(
                "environment.detection.session", return_value={"estado": "ok"}), contextlib.redirect_stdout(io.StringIO()):
            cli = build_cli(options)
            changes.update(file_manager="disabled", browser="inexistente-para-teste")
            cli.command("/config reload")
            self.assertFalse(cli.agent.registry.available(cli.agent.registry.get("abrir_pasta")))
            self.assertFalse(cli.agent.registry.available(cli.agent.registry.get("abrir_site")))
            self.assertIn("indisponível", cli.environment.apps.resolve("browser")[1])
