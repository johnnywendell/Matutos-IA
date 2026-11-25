import unittest
from unittest.mock import Mock

from core.exceptions import ToolError
from core.permissions import Permissions, Policy, Risk
from core.tool_registry import Tool, ToolRegistry, object_schema


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.run_tool = Mock(return_value={"ok": True})
        self.tool = Tool("teste", "Teste", object_schema({"n": {"type": "integer"}}, ("n",)),
                         self.run_tool, "teste", Risk.SYSTEM, Policy.ALLOW)
        self.registry = ToolRegistry()
        self.registry.register(self.tool)
        self.permissions = Permissions({}, Mock())
        self.allowed = {"teste"}

    def test_registration_and_filtering(self):
        self.assertIs(self.registry.get("teste"), self.tool)
        self.assertEqual(self.registry.definitions(set()), [])
        self.assertEqual(self.registry.definitions(self.allowed)[0]["function"]["parameters"], self.tool.schema)
        with self.assertRaises(ValueError):
            self.registry.register(self.tool)
        with self.assertRaisesRegex(ToolError, "inexistente"):
            self.registry.get("inexistente")
        with self.assertRaisesRegex(ToolError, "perfil"):
            self.registry.execute("teste", {"n": 1}, set(), self.permissions)

    def test_validation_and_execution_error(self):
        for args in ({}, {"n": True}, {"n": 1, "x": 0}, {"n": "1"}):
            with self.subTest(args=args), self.assertRaises(ToolError):
                self.registry.execute("teste", args, self.allowed, self.permissions)
        self.run_tool.assert_not_called()
        self.assertEqual(self.registry.execute("teste", {"n": 1}, self.allowed, self.permissions), {"ok": True})
        self.run_tool.side_effect = OSError("dado privado")
        with self.assertRaisesRegex(ToolError, "^Falha na execução da ferramenta"):
            self.registry.execute("teste", {"n": 1}, self.allowed, self.permissions)
