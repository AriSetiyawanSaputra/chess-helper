"""Tes integrasi browser: pembaca DOM, konversi FEN, dan overlay SVG."""

from __future__ import annotations

import html
import unittest
from pathlib import Path

import chess
from playwright.sync_api import sync_playwright

from chesshelper.dom import find_snapshot
from chesshelper.overlay import (
    clear_arrow,
    draw_arrow,
    draw_arrows,
    install_overlay,
)
from chesshelper.tracker import BoardTracker

DEMO_URL = (Path(__file__).resolve().parent / "board_demo.html").as_uri()


class BrowserIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self) -> None:
        self.page = self.browser.new_page(viewport={"width": 1000, "height": 900})

    def tearDown(self) -> None:
        self.page.close()

    def test_chess_com_style_dom_and_overlay(self) -> None:
        self.page.goto(DEMO_URL)
        hit = find_snapshot(self.page, preferred_frame=None)
        self.assertIsNotNone(hit)
        snapshot, frame = hit
        self.assertEqual(len(snapshot.pieces), 32)
        self.assertEqual(snapshot.orientation, "white")
        self.assertEqual(snapshot.turn, "white")

        tracker = BoardTracker()
        board, changed, reason = tracker.update(snapshot)
        self.assertTrue(changed)
        self.assertEqual(reason, "awal")
        self.assertEqual(board.fen(), chess.STARTING_FEN)

        self.assertTrue(install_overlay(frame))
        candidates = [
            ("e2", "e4", 56),
            ("d2", "d4", 18),
            ("g1", "f3", 11),
        ]
        self.assertTrue(draw_arrows(frame, candidates, snapshot.orientation))
        self.page.wait_for_timeout(100)

        info = self.page.evaluate(
            """() => {
                const svg = document.getElementById('__chess_helper_arrow__');
                const board = document.querySelector('[data-chess-helper-board="current"]');
                const br = board.getBoundingClientRect();
                const sr = svg.getBoundingClientRect();
                const style = getComputedStyle(svg);
                const groups = [...svg.querySelectorAll('g[data-rank]')];
                return {
                  display: style.display,
                  pointerEvents: style.pointerEvents,
                  background: style.backgroundColor,
                  board: [br.left, br.top, br.width, br.height],
                  svg: [sr.left, sr.top, sr.width, sr.height],
                  ranks: groups.map((g) => g.getAttribute('data-rank')),
                  items: groups.map((g) => {
                    const poly = g.querySelector('polyline');
                    const head = g.querySelector('polygon');
                    const dot = g.querySelector('circle');
                    const rect = g.querySelector('rect');
                    const text = g.querySelector('text');
                    return {
                      rank: Number(g.getAttribute('data-rank')),
                      color: g.getAttribute('data-color'),
                      stroke: poly.getAttribute('stroke'),
                      width: Number(poly.getAttribute('stroke-width')),
                      opacity: Number(poly.getAttribute('opacity')),
                      dot: [Number(dot.getAttribute('cx')), Number(dot.getAttribute('cy'))],
                      points: poly.getAttribute('points').trim().split(/\\s+/)
                        .map((p) => p.split(',').map(Number)),
                      tip: head.getAttribute('points').trim().split(/\\s+/)[0]
                        .split(',').map(Number),
                      headOpacity: Number(head.getAttribute('opacity')),
                      badge: text ? text.textContent : null,
                      badgeColor: text ? text.getAttribute('fill') : null,
                      badgeFill: rect ? rect.getAttribute('fill') : null,
                      badgeTop: rect ? Number(rect.getAttribute('y')) : null,
                      badgeBottom: rect
                        ? Number(rect.getAttribute('y')) + Number(rect.getAttribute('height'))
                        : null,
                      badgeOpacity: rect ? rect.getAttribute('opacity') : null
                    };
                  })
                };
            }"""
        )
        self.assertEqual(info["display"], "block")
        self.assertEqual(info["pointerEvents"], "none")
        self.assertIn(info["background"], ("rgba(0, 0, 0, 0)", "transparent"))
        for expected, actual in zip(info["board"], info["svg"]):
            self.assertAlmostEqual(expected, actual, delta=1.0)

        # Opsi 3 digambar lebih dulu; opsi 1 terakhir (paling atas).
        self.assertEqual(info["ranks"], ["3", "2", "1"])
        by_rank = {item["rank"]: item for item in info["items"]}
        self.assertEqual(by_rank[1]["stroke"], "#00d2ff")
        self.assertEqual(by_rank[2]["stroke"], "#ffd000")
        self.assertEqual(by_rank[3]["stroke"], "#ff5e5e")
        self.assertGreater(by_rank[1]["width"], by_rank[2]["width"])
        self.assertGreater(by_rank[2]["width"], by_rank[3]["width"])
        self.assertAlmostEqual(by_rank[1]["opacity"], 0.9)
        self.assertAlmostEqual(by_rank[2]["opacity"], 0.8)
        self.assertAlmostEqual(by_rank[3]["opacity"], 0.65)
        self.assertAlmostEqual(by_rank[1]["headOpacity"], 0.9)

        # Pangkal dan ujung panah tepat di titik tengah petak.
        self.assertEqual(by_rank[1]["dot"], [4.5, 6.5])   # e2
        self.assertEqual(by_rank[1]["tip"], [4.5, 4.5])   # e4
        self.assertEqual(by_rank[2]["dot"], [3.5, 6.5])   # d2
        self.assertEqual(by_rank[2]["tip"], [3.5, 4.5])   # d4
        self.assertEqual(by_rank[3]["dot"], [6.5, 7.5])   # g1

        # Kuda g1->f3: lurus 2 petak lalu berbelok 1 petak ke pusat f3.
        self.assertEqual(len(by_rank[3]["points"]), 3)
        self.assertEqual(by_rank[3]["points"][1], [6.5, 5.5])
        self.assertEqual(by_rank[3]["tip"], [5.5, 5.5])
        self.assertEqual(len(by_rank[1]["points"]), 2)

        # Badge persentase berwarna senada, di atas petak tujuan.
        self.assertEqual(by_rank[1]["badge"], "56%")
        self.assertEqual(by_rank[2]["badge"], "18%")
        self.assertEqual(by_rank[3]["badge"], "11%")
        self.assertEqual(by_rank[1]["badgeColor"], "#00d2ff")
        self.assertEqual(by_rank[2]["badgeColor"], "#ffd000")
        self.assertEqual(by_rank[3]["badgeColor"], "#ff5e5e")
        self.assertEqual(by_rank[1]["badgeFill"], "rgba(15, 23, 42, 0.88)")
        self.assertIsNone(by_rank[1]["badgeOpacity"])
        self.assertLess(by_rank[1]["badgeBottom"], 4.0)  # di atas petak e4
        self.assertLess(by_rank[3]["badgeBottom"], 5.0)  # di atas petak f3

        # Jika halaman menghapus SVG, controller harus membuatnya lagi.
        self.page.evaluate(
            "document.getElementById('__chess_helper_arrow__').remove()"
        )
        self.page.wait_for_timeout(100)
        self.assertEqual(
            self.page.evaluate(
                "document.querySelectorAll('#__chess_helper_arrow__ g[data-rank]').length"
            ),
            3,
        )

        # Langkah e2-e4 harus terdeteksi dan menghasilkan FEN baru.
        self.page.evaluate("demoMove('e2', 'e4')")
        self.page.wait_for_timeout(100)
        hit2 = find_snapshot(self.page, preferred_frame=frame)
        self.assertIsNotNone(hit2)
        snapshot2, frame = hit2
        self.assertEqual(snapshot2.turn, "black")
        self.assertEqual(snapshot2.last_move, ("e2", "e4"))
        board2, changed, reason = tracker.update(snapshot2)
        self.assertTrue(changed)
        self.assertEqual(reason, "langkah")
        self.assertEqual(board2.turn, chess.BLACK)
        self.assertEqual(board2.piece_at(chess.E4), chess.Piece.from_symbol("P"))
        self.assertTrue(board2.is_valid())

        # Membalik papan tidak boleh mengubah FEN.
        self.page.evaluate("demoFlip()")
        self.page.wait_for_timeout(100)
        hit3 = find_snapshot(self.page, preferred_frame=frame)
        self.assertIsNotNone(hit3)
        snapshot3, frame = hit3
        self.assertEqual(snapshot3.orientation, "black")
        board3, changed, reason = tracker.update(snapshot3)
        self.assertFalse(changed)
        self.assertEqual(reason, "sama")
        self.assertEqual(board3.board_fen(), board2.board_fen())

        # Panah digambar dengan orientasi hitam (arah koordinat terbalik).
        self.assertTrue(draw_arrows(frame, candidates, "black"))
        self.page.wait_for_timeout(100)
        flipped = self.page.evaluate(
            """() => {
                const groups = [...document.querySelectorAll(
                  '#__chess_helper_arrow__ g[data-rank]'
                )];
                const pick = (rank) => {
                  const g = groups.find((el) => el.getAttribute('data-rank') === String(rank));
                  const poly = g.querySelector('polyline');
                  const dot = g.querySelector('circle');
                  const head = g.querySelector('polygon');
                  return {
                    dot: [Number(dot.getAttribute('cx')), Number(dot.getAttribute('cy'))],
                    points: poly.getAttribute('points').trim().split(/\\s+/)
                      .map((p) => p.split(',').map(Number)),
                    tip: head.getAttribute('points').trim().split(/\\s+/)[0]
                      .split(',').map(Number)
                  };
                };
                return {best: pick(1), knight: pick(3)};
            }"""
        )
        self.assertEqual(flipped["best"]["dot"], [3.5, 1.5])  # e2
        self.assertEqual(flipped["best"]["tip"], [3.5, 3.5])  # e4
        self.assertEqual(flipped["knight"]["dot"], [1.5, 0.5])  # g1
        self.assertEqual(flipped["knight"]["points"][1], [1.5, 2.5])
        self.assertEqual(flipped["knight"]["tip"], [2.5, 2.5])  # f3

        clear_arrow(frame)
        self.page.wait_for_timeout(50)
        self.assertEqual(
            self.page.evaluate(
                "getComputedStyle(document.getElementById('__chess_helper_arrow__')).display"
            ),
            "none",
        )

    def test_lichess_style_dom(self) -> None:
        self.page.set_content(
            """<!doctype html>
            <meta charset="utf-8">
            <style>
              html, body { margin: 0; }
              .cg-wrap { position: relative; width: 400px; height: 400px; }
              cg-board { position: absolute; inset: 0; display: block; background: #eee; }
              piece { position: absolute; width: 12.5%; height: 12.5%;
                      display: block; background: #333; border-radius: 50%; }
            </style>
            <div class="cg-wrap orientation-black">
              <cg-board>
                <piece class="white king" style="transform: translate(300px, 0px);"></piece>
                <piece class="black king" style="transform: translate(0px, 300px);"></piece>
              </cg-board>
            </div>"""
        )
        hit = find_snapshot(self.page, preferred_frame=None)
        self.assertIsNotNone(hit)
        snapshot, frame = hit
        self.assertEqual(snapshot.orientation, "black")
        self.assertEqual(snapshot.pieces.get("b1"), "K")
        self.assertEqual(snapshot.pieces.get("h7"), "k")

        tracker = BoardTracker(turn_override="white")
        board, changed, _ = tracker.update(snapshot)
        self.assertTrue(changed)
        self.assertIsNotNone(board)
        self.assertEqual(
            board.board_fen(),
            "8/7k/8/8/8/8/8/1K6",
        )
        self.assertTrue(board.is_valid())

        self.assertTrue(install_overlay(frame))
        self.assertTrue(draw_arrow(frame, "a1", "h8", "black"))
        self.page.wait_for_timeout(100)
        geometry = frame.evaluate(
            """() => {
                const poly = document.querySelector('#__chess_helper_arrow__ polyline');
                const head = document.querySelector('#__chess_helper_arrow__ polygon');
                const dot = document.querySelector('#__chess_helper_arrow__ circle');
                return {
                  start: [Number(dot.getAttribute('cx')), Number(dot.getAttribute('cy'))],
                  points: poly.getAttribute('points').trim().split(/\\s+/)
                    .map((p) => p.split(',').map(Number)),
                  tip: head.getAttribute('points').trim().split(/\\s+/)[0]
                    .split(',').map(Number)
                };
            }"""
        )
        # a1 -> h8 dengan papan hitam: pangkal kanan-atas, ujung kiri-bawah.
        self.assertEqual(geometry["start"], [7.5, 0.5])
        self.assertEqual(geometry["tip"], [0.5, 7.5])
        self.assertEqual(len(geometry["points"]), 2)

    def test_turn_indicator_with_color_on_child(self) -> None:
        self.page.set_content(
            """<!doctype html>
            <meta charset="utf-8">
            <style>
              html, body { margin: 0; }
              .clock-player-turn { width: 120px; height: 40px; background: #ddd; }
              .board { position: relative; width: 320px; height: 320px; background: #eee; }
              .piece { position: absolute; width: 12.5%; height: 12.5%; background: #222; }
            </style>
            <div class="clock-player-turn"><span class="clock-black">5:00</span></div>
            <div class="board">
              <div class="piece wk square-51" style="left: 50%; top: 87.5%"></div>
              <div class="piece bk square-58" style="left: 87.5%; top: 0%"></div>
            </div>"""
        )
        hit = find_snapshot(self.page, preferred_frame=None)
        self.assertIsNotNone(hit)
        snapshot, _ = hit
        self.assertEqual(snapshot.turn, "black")

    def test_board_inside_iframe(self) -> None:
        board_html = """
        <!doctype html><meta charset="utf-8">
        <style>
          html, body { margin: 0; background: #fff; }
          .board { position: relative; width: 320px; height: 320px; background: #ddd; }
          .piece { position: absolute; width: 12.5%; height: 12.5%; background: #222; }
          .piece.wk { background: #fff; border: 1px solid #222; }
        </style>
        <div class="board">
          <div class="piece wk square-51" style="left: 50%; top: 87.5%"></div>
          <div class="piece bk square-58" style="left: 87.5%; top: 0%"></div>
        </div>
        """
        srcdoc = html.escape(board_html, quote=True)
        self.page.set_content(
            f'<iframe srcdoc="{srcdoc}" style="width: 500px; height: 500px; border: 0"></iframe>'
        )
        self.page.wait_for_timeout(400)
        hit = find_snapshot(self.page, preferred_frame=None)
        self.assertIsNotNone(hit)
        snapshot, frame = hit
        self.assertIsNot(frame, self.page.main_frame)
        self.assertEqual(snapshot.pieces.get("e1"), "K")
        self.assertEqual(snapshot.pieces.get("e8"), "k")

        tracker = BoardTracker(turn_override="white")
        board, changed, _ = tracker.update(snapshot)
        self.assertTrue(changed)
        self.assertIsNotNone(board)
        self.assertTrue(board.is_valid())

        self.assertTrue(install_overlay(frame))
        self.assertTrue(draw_arrow(frame, "e1", "e8", "white"))
        self.page.wait_for_timeout(100)
        self.assertTrue(
            frame.evaluate(
                "!!document.querySelector('#__chess_helper_arrow__ g[data-rank]')"
            )
        )


if __name__ == "__main__":
    unittest.main()
