import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
from argparse import Namespace
from pathlib import Path
from unittest.mock import patch

from harness_fixture import read_config
from harness_fixture import build_cli

PROMPTS = {
    "A": "Pesquise na internet o que é o framework FastAPI, quais são suas principais funcionalidades e apresente as fontes consultadas.",
    "B": "Pesquise qual é a versão estável mais recente do Django e quais foram as principais novidades dessa versão. Consulte a documentação oficial.",
    "C": "Compare Django, FastAPI e Flask utilizando múltiplas fontes oficiais. Apresente uma tabela comparativa.",
    "D": "Pesquise três bibliotecas Python para automação de navegadores, compare suas funcionalidades, vantagens e limitações e apresente referências.",
}


def vram():
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=2, check=True)
        return [int(line) for line in result.stdout.splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return []


@unittest.skipUnless(os.environ.get("RESEARCH_REAL") == "1", "pesquisa pública real opcional")
class ResearchReal(unittest.TestCase):
    def test_research_in_successive_turns(self):
        alias = os.environ.get("RESEARCH_ALIAS", "9b")
        with tempfile.TemporaryDirectory() as folder:
            def config(path):
                data = read_config(path)
                if path == "config/settings.json":
                    data["database_path"] = str(Path(folder) / "data" / "assistant.db")
                return data

            with patch("core.runtime.read_config", side_effect=config), patch("core.runtime.configure"), patch("main.notify"), patch("main.confirm", return_value=False) as confirm:
                cli = build_cli(Namespace(temporary=False, read_memories=False, model=alias, resume=None))
                print("MODELO", cli.model(), flush=True)
                try:
                    for case, prompt in PROMPTS.items():
                        if case not in os.environ.get("RESEARCH_CASES", "ABCD"):
                            continue
                        with self.subTest(case=case, alias=alias):
                            probes = vram()
                            stop = threading.Event()

                            def sample():
                                while not stop.wait(2):
                                    probes.extend(vram())

                            worker = threading.Thread(target=sample, daemon=True)
                            worker.start()
                            confirm.reset_mock()
                            try:
                                answer = cli.response(prompt)
                            finally:
                                stop.set()
                                worker.join()
                            sources = [cli.web.sources.get(key)["url"] for key in sorted(cli.web.sources.used)]
                            print(json.dumps({"modelo": alias, "caso": case, "medidas": cli.agent.context.task,
                                              "web": dict(cli.web.counts), "fontes": sources, "pedidos": confirm.call_count,
                                              "vram_total_mib_max": max(probes, default=None), "resposta": answer},
                                             ensure_ascii=False), flush=True)
                            self.assertTrue(sources)
                            self.assertIn("Fontes consultadas", answer)
                            self.assertNotIn("não comportou", answer)
                            if case == "A":
                                self.assertIn("fastapi.tiangolo.com", answer)
                                self.assertRegex(answer.casefold(), r"valida|openapi|assíncron")
                            if case == "B":
                                self.assertIn("djangoproject.com", answer)
                                self.assertIsNotNone(cli.web.release)
                                self.assertIn(cli.web.release["versao"], answer)
                                self.assertIn(f"/releases/{cli.web.release['versao']}/", answer)
                            if case == "C":
                                self.assertTrue(all(name in answer.lower() for name in ("django", "fastapi", "flask")))
                                self.assertIn("|", answer)
                            if case == "D":
                                self.assertGreaterEqual(len(sources), 3)
                                self.assertTrue(all(name in answer.lower() for name in ("selenium", "playwright", "splinter")))
                finally:
                    cli.agent.client.unload(cli.model())


@unittest.skipUnless(os.environ.get("POLICY_REAL") == "1", "validação pública de permissões opcional")
class PolicyReal(unittest.TestCase):
    def test_policy_reload_public_and_sensitive(self):
        from core.permissions import Permissions
        from core.exceptions import ToolError

        with tempfile.TemporaryDirectory() as folder, open(os.devnull, "w") as output, patch("main.notify"), patch("sys.stdout", new=output):
            cli = build_cli(Namespace(temporary=True, read_memories=False, model="9b", resume=None))
            path = Path(folder) / "permissions.json"
            prompts = []
            path.write_text("{}")
            perms = Permissions({}, lambda name, args: prompts.append(name) or True, path)
            cli.agent.permissions = cli.web.permissions = perms
            for value, count in (("allow", 0), ("ask", 1), ("deny", 0)):
                path.write_text(json.dumps({"internet": {"search_public": value}, "terminal": {"execute": "allow"}}))
                cli.command("/permissions reload")
                cli.web.begin("Pesquise Python na internet", cli.model())
                prompts.clear()
                if value == "deny":
                    with self.assertRaises(ToolError):
                        cli.web.search(["Python"])
                    self.assertEqual(cli.web.counts["queries"], 0)
                else:
                    self.assertTrue(cli.web.search(["Python"])["resultados"])
                    self.assertEqual(cli.web.counts["queries"], 1)
                self.assertEqual(len(prompts), count)
            self.assertEqual(perms.describe("terminal.execute")["efetiva"], "ask")
