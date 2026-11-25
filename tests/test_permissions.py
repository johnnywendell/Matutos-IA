import unittest
from unittest.mock import Mock

from core.permissions import Permissions, Policy, Risk


class PermissionsTest(unittest.TestCase):
    def test_policies(self):
        confirm = Mock(return_value=False)
        rules = Permissions({"terminal": "allow", "arquivo": "deny"}, confirm)
        self.assertEqual(rules.check("sistema", {}, Policy.ALLOW, Risk.SYSTEM), "automática")
        self.assertEqual(rules.check("arquivo", {}, Policy.ALLOW, Risk.READ), "proibida")
        confirm.assert_not_called()
        self.assertEqual(rules.check("terminal", {"cwd": "/"}, Policy.ASK, Risk.COMMAND), "recusada")
        confirm.assert_called_once_with("terminal", {"cwd": "/"})
        confirm.return_value = True
        self.assertEqual(rules.check("terminal", {}, Policy.ALLOW, Risk.COMMAND), "confirmada")
        self.assertEqual(rules.check("limpeza", {}, Policy.ALLOW, Risk.DESTRUCTIVE), "proibida")
