"""Tes opsi CLI dan pemilihan tab pada mode CDP."""

from __future__ import annotations

import unittest

from chesshelper.app import (
    EDGE_CHANNEL,
    STEALTH_INIT_SCRIPT,
    _apply_stealth,
    _persistent_launch_options,
    _pick_initial_page,
    build_parser,
)


class FakePage:
    def __init__(self, url: str, visible: bool = True) -> None:
        self.url = url
        self.visible = visible

    def evaluate(self, _expression: str) -> str:
        return "visible" if self.visible else "hidden"


class FakeContext:
    def __init__(self) -> None:
        self.scripts: list[str] = []

    def add_init_script(self, script: str) -> None:
        self.scripts.append(script)


class ParserTests(unittest.TestCase):
    def test_cdp_url_defaults_to_none(self) -> None:
        args = build_parser().parse_args([])
        self.assertIsNone(args.cdp_url)

    def test_cdp_url_is_parsed(self) -> None:
        args = build_parser().parse_args(
            ["--cdp-url", "http://127.0.0.1:9222"]
        )
        self.assertEqual(args.cdp_url, "http://127.0.0.1:9222")


class EdgeLaunchTests(unittest.TestCase):
    def test_uses_msedge_channel(self) -> None:
        options = _persistent_launch_options(headless=False)
        self.assertEqual(EDGE_CHANNEL, "msedge")
        self.assertEqual(options["channel"], "msedge")

    def test_hides_automation_flags(self) -> None:
        options = _persistent_launch_options(headless=False)
        self.assertEqual(
            options["ignore_default_args"], ["--enable-automation"]
        )
        self.assertIn(
            "--disable-blink-features=AutomationControlled", options["args"]
        )

    def test_does_not_override_user_agent(self) -> None:
        for headless in (False, True):
            options = _persistent_launch_options(headless=headless)
            self.assertNotIn("user_agent", options)

    def test_window_flags_depend_on_headless(self) -> None:
        visible = _persistent_launch_options(headless=False)
        headless = _persistent_launch_options(headless=True)
        self.assertIn("--start-maximized", visible["args"])
        self.assertNotIn("--start-maximized", headless["args"])

    def test_stealth_script_installed_on_context(self) -> None:
        context = FakeContext()
        _apply_stealth(context)
        self.assertEqual(context.scripts, [STEALTH_INIT_SCRIPT])
        self.assertIn("webdriver", STEALTH_INIT_SCRIPT)


class PageSelectionTests(unittest.TestCase):
    def test_prefers_visible_chess_com_tab(self) -> None:
        hidden_chess = FakePage("https://www.chess.com/game/live/1", False)
        visible_other = FakePage("https://example.com/", True)
        visible_chess = FakePage("https://www.chess.com/play/computer", True)
        chosen = _pick_initial_page([hidden_chess, visible_other, visible_chess])
        self.assertIs(chosen, visible_chess)

    def test_falls_back_to_chess_com_even_if_hidden(self) -> None:
        hidden_chess = FakePage("https://www.chess.com/game/live/1", False)
        visible_other = FakePage("https://example.com/", True)
        chosen = _pick_initial_page([hidden_chess, visible_other])
        self.assertIs(chosen, hidden_chess)

    def test_without_chess_com_prefers_visible_tab(self) -> None:
        hidden = FakePage("https://example.com/a", False)
        visible = FakePage("https://example.com/b", True)
        chosen = _pick_initial_page([hidden, visible])
        self.assertIs(chosen, visible)

    def test_empty_page_list_raises(self) -> None:
        with self.assertRaises(ValueError):
            _pick_initial_page([])


if __name__ == "__main__":
    unittest.main()
