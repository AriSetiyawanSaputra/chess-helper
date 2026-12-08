"""Tes engine: MultiPV 3, persentase kandidat, dan bestmove legal."""

from __future__ import annotations

import time
import unittest
from pathlib import Path

import chess
import chess.engine

from chesshelper.engine import (
    StockfishAnalyzer,
    percentages_from_scores,
    score_to_quality,
)

ENGINE = Path(__file__).resolve().parent.parent / "stockfish.exe"


class PercentageTests(unittest.TestCase):
    def test_sum_is_100_and_sorted(self) -> None:
        percentages = percentages_from_scores([120, 40, -10])
        self.assertEqual(len(percentages), 3)
        self.assertEqual(sum(percentages), 100)
        self.assertGreaterEqual(percentages[0], percentages[1])
        self.assertGreaterEqual(percentages[1], percentages[2])
        self.assertEqual(percentages[0], max(percentages))

    def test_equal_scores_are_balanced(self) -> None:
        percentages = percentages_from_scores([0, 0, 0])
        self.assertEqual(sum(percentages), 100)
        self.assertLessEqual(max(percentages) - min(percentages), 1)

    def test_big_gap_favors_best(self) -> None:
        percentages = percentages_from_scores([300, 0, -300])
        self.assertEqual(sum(percentages), 100)
        self.assertGreater(percentages[0], 95)

    def test_edge_cases(self) -> None:
        self.assertEqual(percentages_from_scores([]), [])
        self.assertEqual(percentages_from_scores([42]), [100])

    def test_score_to_quality_regular_and_mate(self) -> None:
        cp = chess.engine.PovScore(chess.engine.Cp(35), chess.WHITE)
        self.assertEqual(score_to_quality(cp), 35)

        mate_in_2 = chess.engine.PovScore(chess.engine.Mate(2), chess.WHITE)
        mate_in_5 = chess.engine.PovScore(chess.engine.Mate(5), chess.WHITE)
        being_mated = chess.engine.PovScore(chess.engine.Mate(-2), chess.WHITE)
        self.assertGreater(score_to_quality(mate_in_2), score_to_quality(mate_in_5))
        self.assertGreater(score_to_quality(mate_in_5), 0)
        self.assertLess(score_to_quality(being_mated), 0)


class StockfishAnalyzerTests(unittest.TestCase):
    def test_returns_three_legal_candidates(self) -> None:
        self.assertTrue(ENGINE.exists(), f"Stockfish tidak ada: {ENGINE}")
        analyzer = StockfishAnalyzer(ENGINE, move_time=0.3, threads=1, hash_mb=32)
        analyzer.start()
        try:
            self.assertTrue(analyzer.ready.wait(timeout=30))
            self.assertIsNone(analyzer.fatal_error)

            analyzer.submit(chess.STARTING_FEN, 11)
            result = None
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                for item in analyzer.poll():
                    self.assertFalse(item.fatal, msg=item.error)
                    if item.version == 11:
                        result = item
                if result is not None:
                    break
                time.sleep(0.03)

            self.assertIsNotNone(result)
            self.assertIsNone(result.error)
            self.assertEqual(len(result.candidates), 3)
            self.assertEqual(result.best_move, result.candidates[0].move)

            percentages = [candidate.percentage for candidate in result.candidates]
            self.assertEqual(sum(percentages), 100)
            self.assertEqual(
                percentages,
                sorted(percentages, reverse=True),
            )

            board = chess.Board()
            for candidate in result.candidates:
                move = chess.Move.from_uci(candidate.move)
                self.assertIn(move, board.legal_moves)
                self.assertTrue(candidate.pv)
                self.assertTrue(
                    candidate.score_cp is not None or candidate.mate is not None
                )
                self.assertGreaterEqual(candidate.percentage, 0)
                self.assertLessEqual(candidate.percentage, 100)
        finally:
            analyzer.close()


if __name__ == "__main__":
    unittest.main()
