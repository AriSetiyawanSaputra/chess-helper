"""Unit test untuk konversi penempatan bidak -> FEN."""

from __future__ import annotations

import unittest

import chess

from chesshelper.dom import BoardSnapshot
from chesshelper.tracker import BoardTracker, board_pieces


def snapshot(
    board: chess.Board,
    *,
    orientation: str = "white",
    turn: str | None = None,
    last_move: tuple[str, str] | None = None,
) -> BoardSnapshot:
    return BoardSnapshot(
        pieces=board_pieces(board),
        orientation=orientation,
        turn=turn,
        last_move=last_move,
    )


class BoardTrackerTests(unittest.TestCase):
    def test_initial_start_position(self) -> None:
        tracker = BoardTracker()
        board, changed, reason = tracker.update(snapshot(chess.Board()))
        self.assertTrue(changed)
        self.assertEqual(reason, "awal")
        self.assertIsNotNone(board)
        self.assertEqual(board.fen(), chess.STARTING_FEN)

    def test_tracks_moves_and_metadata_exactly(self) -> None:
        reference = chess.Board()
        tracker = BoardTracker()
        self.assertEqual(tracker.update(snapshot(reference))[0].fen(), reference.fen())

        for uci in (
            "e2e4",
            "e7e5",
            "g1f3",
            "b8c6",
            "f1c4",
            "f8c5",
            "e1g1",  # rokade putih
            "g8f6",
            "c4e2",  # uskup kembali agar g8 tidak diserang
            "e8g8",  # rokade hitam
            "d2d3",
            "d7d6",
        ):
            reference.push_uci(uci)
            board, changed, reason = tracker.update(snapshot(reference))
            self.assertTrue(changed, msg=f"{uci}: {reason}")
            self.assertEqual(
                board.fen(),
                reference.fen(),
                msg=f"FEN berbeda setelah {uci}",
            )
            self.assertTrue(board.is_valid())

        self.assertEqual(board.turn, chess.WHITE)
        self.assertEqual(board.castling_rights, 0)

    def test_en_passant(self) -> None:
        reference = chess.Board()
        tracker = BoardTracker()
        tracker.update(snapshot(reference))

        for uci in ("e2e4", "a7a6", "e4e5", "d7d5"):
            reference.push_uci(uci)
            board, changed, _ = tracker.update(snapshot(reference))
            self.assertTrue(changed)
            self.assertEqual(board.fen(), reference.fen())

        reference.push_uci("e5d6")
        board, changed, _ = tracker.update(snapshot(reference))
        self.assertTrue(changed)
        self.assertEqual(board.fen(), reference.fen())
        self.assertEqual(board.piece_at(chess.D6), chess.Piece.from_symbol("P"))
        self.assertIsNone(board.piece_at(chess.D5))

    def test_uses_last_move_hint_for_initial_turn(self) -> None:
        reference = chess.Board()
        reference.push_uci("e2e4")
        tracker = BoardTracker()
        board, changed, _ = tracker.update(
            snapshot(reference, turn=None, last_move=("e2", "e4"))
        )
        self.assertTrue(changed)
        self.assertIsNotNone(board)
        self.assertEqual(board.turn, chess.BLACK)
        self.assertEqual(board.board_fen(), reference.board_fen())

    def test_turn_override_for_initial_midgame(self) -> None:
        reference = chess.Board()
        reference.push_uci("e2e4")
        tracker = BoardTracker(turn_override="black")
        board, _, _ = tracker.update(snapshot(reference, turn=None))
        self.assertIsNotNone(board)
        self.assertEqual(board.turn, chess.BLACK)

    def test_resync_when_board_jumps(self) -> None:
        tracker = BoardTracker()
        tracker.update(snapshot(chess.Board()))

        # Penempatan yang bukan hasil satu langkah legal dari posisi awal.
        jumped = chess.Board()
        jumped.push_uci("e2e4")
        jumped.remove_piece_at(chess.B1)  # kuda hilang
        snap = snapshot(jumped, turn=None)

        board, changed, reason = tracker.update(snap)
        self.assertFalse(changed)
        self.assertEqual(reason, "menunggu")
        board, changed, reason = tracker.update(snap)
        self.assertTrue(changed)
        self.assertEqual(reason, "susun ulang")
        self.assertIsNotNone(board)
        self.assertTrue(board.is_valid())
        # Putih baru saja bergerak (pion e4 muncul, kuda b1 hilang).
        self.assertEqual(board.turn, chess.BLACK)
        self.assertEqual(board.board_fen(), jumped.board_fen())

    def test_invalid_placement_without_kings(self) -> None:
        tracker = BoardTracker()
        snap = BoardSnapshot(
            pieces={"e4": "P", "d5": "p"},
            orientation="white",
        )
        board, changed, reason = tracker.update(snap)
        self.assertIsNone(board)
        self.assertTrue(changed)
        self.assertEqual(reason, "tidak valid")

    def test_flipped_orientation_does_not_change_fen(self) -> None:
        reference = chess.Board()
        reference.push_uci("d2d4")
        tracker = BoardTracker()
        board, _, _ = tracker.update(snapshot(reference, orientation="black"))
        self.assertIsNotNone(board)
        self.assertEqual(board.board_fen(), reference.board_fen())

    def test_promotion(self) -> None:
        reference = chess.Board("8/P7/8/8/8/8/7k/4K3 w - - 0 1")
        tracker = BoardTracker(turn_override="white")
        board, _, _ = tracker.update(snapshot(reference, turn="white"))
        self.assertIsNotNone(board)
        reference.push_uci("a7a8q")
        board, changed, _ = tracker.update(snapshot(reference, turn="black"))
        self.assertTrue(changed)
        self.assertEqual(board.piece_at(chess.A8), chess.Piece.from_symbol("Q"))
        self.assertEqual(board.board_fen(), reference.board_fen())
        self.assertEqual(board.turn, chess.BLACK)


if __name__ == "__main__":
    unittest.main()
