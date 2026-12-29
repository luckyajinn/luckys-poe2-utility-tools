import json
import tempfile
import unittest
from pathlib import Path

from luckys_tools import core


class ToolChoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.old = (core.CONFIG_PATH, core.INSTALL_TOOLS_PATH, core.TOOLS_SELECTED_PATH)
        core.CONFIG_PATH = d / "config.json"
        core.INSTALL_TOOLS_PATH = d / "install_tools.txt"
        core.TOOLS_SELECTED_PATH = d / "tools_selected.txt"
        core.save_json(core.CONFIG_PATH, {"seen_version": "1.7.1"})

    def tearDown(self):
        core.CONFIG_PATH, core.INSTALL_TOOLS_PATH, core.TOOLS_SELECTED_PATH = self.old
        self.tmp.cleanup()

    def test_parse(self):
        self.assertEqual(core.tools_from_text("cx,br"), {"cx": True, "lb": False, "br": True})
        self.assertEqual(core.tools_from_text(" LB \n"), {"cx": False, "lb": True, "br": False})
        self.assertIsNone(core.tools_from_text("ritual,xyz"))

    def test_existing_install_keeps_every_tool(self):
        self.assertEqual(core.load_config()["tools"], {"cx": True, "lb": True, "br": True})
        self.assertEqual(core.TOOLS_SELECTED_PATH.read_text(), "cx,lb,br")

    def test_setup_choice_applies_once(self):
        core.INSTALL_TOOLS_PATH.write_text("cx,br")
        cfg = core.load_config()
        self.assertEqual(cfg["tools"], {"cx": True, "lb": False, "br": True})
        self.assertFalse(core.INSTALL_TOOLS_PATH.exists())
        self.assertEqual(core.TOOLS_SELECTED_PATH.read_text(), "cx,br")
        self.assertEqual(core.load_config()["tools"], {"cx": True, "lb": False, "br": True})

    def test_never_all_off(self):
        core.save_json(core.CONFIG_PATH, {"tools": {"cx": False, "lb": False, "br": False}})
        self.assertEqual(core.load_config()["tools"], {"cx": True, "lb": True, "br": True})

    def test_tool_on(self):
        cfg = {"tools": {"cx": True, "lb": False, "br": True}}
        self.assertFalse(core.tool_on(cfg, "lb"))
        self.assertTrue(core.tool_on(cfg, "pc"))       # not one of the three: always on
        self.assertTrue(core.tool_on(cfg, "app"))
