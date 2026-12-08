"""Pelacak posisi: ubah bidak yang terlihat menjadi FEN yang selalu legal."""

from __future__ import annotations

import logging

import chess

from .dom import BoardSnapshot

logger = logging.getLogger(__name__)


def pieces_to_placement(pieces: dict[str, str]) -> str:
    """Ubah ``{"e4": "P"}`` menjadi bagian penempatan bidak FEN."""

    rows: list[str] = []
    for rank in range(7, -1, -1):
        row = ""
        empty = 0
        for file in range(8):
            code = pieces.get(chess.square_name(chess.square(file, rank)))
            if code:
                if empty:
                    row += str(empty)
                    empty = 0
                row += code
            else:
                empty += 1
        if empty:
            row += str(empty)
        rows.append(row)
    return "/".join(rows)


def board_pieces(board: chess.Board) -> dict[str, str]:
    """Ambil peta petak -> simbol bidak dari sebuah board."""

    return {
        chess.square_name(square): piece.symbol()
        for square, piece in board.piece_map().items()
    }


def _opposite(color: str) -> str:
    return "black" if color == "white" else "white"


def _infer_moved_color(
    old_pieces: dict[str, str], new_pieces: dict[str, str]
) -> str | None:
    """Tebak warna yang baru saja melangkah dari dua penempatan.

    Petak yang berubah dan kini ditempati warna tertentu menunjukkan warna
    pemain yang baru bergerak (termasuk saat memangsa bidak).
    """

    appeared: set[str] = set()
    for square, code in new_pieces.items():
        old_code = old_pieces.get(square)
        if old_code == code:
            continue
        if old_code is None or old_code.isupper() != code.isupper():
            appeared.add("white" if code.isupper() else "black")

    if len(appeared) == 1:
        return appeared.pop()
    return None


class BoardTracker:
    """Menjaga state :class:`chess.Board` yang sinkron dengan DOM.

    Setiap perubahan penempatan dicocokkan dengan langkah legal dari posisi
    sebelumnya.  Dengan begitu hak rok, en passant, giliran, dan nomor langkah
    ikut terbarui dan FEN yang dihasilkan tetap valid.  Jika DOM melompat
    (misalnya papan baru), state dibangun ulang dari bidak yang terlihat.
    """

    def __init__(self, turn_override: str = "auto") -> None:
        if turn_override not in ("auto", "white", "black"):
            raise ValueError("turn_override harus auto, white, atau black")
        self.turn_override = turn_override
        self.board: chess.Board | None = None
        self._pending_placement: str | None = None
        self._pending_count = 0
        self._invalid_placement: str | None = None

    def reset(self) -> None:
        self.board = None
        self._pending_placement = None
        self._pending_count = 0
        self._invalid_placement = None

    # ------------------------------------------------------------------
    # API utama
    # ------------------------------------------------------------------
    def update(self, snapshot: BoardSnapshot) -> tuple[chess.Board | None, bool, str]:
        """Perbarui posisi.

        Returns
        -------
        (board, changed, reason)
            ``changed`` menandakan posisi berubah dan analisis perlu dijalankan.
        """

        if not snapshot.pieces:
            had_board = self.board is not None
            self.reset()
            return None, had_board, "kosong"

        placement = pieces_to_placement(snapshot.pieces)

        if self.board is not None and self.board.board_fen() == placement:
            return self.board, False, "sama"

        if self.board is None:
            if placement == self._invalid_placement:
                return None, False, "tidak valid"
            board = self._build(snapshot, self._choose_turn(snapshot))
            if board is None:
                self._invalid_placement = placement
                logger.warning("Penempatan bidak tidak membentuk FEN yang valid")
                return None, True, "tidak valid"
            self._invalid_placement = None
            self.board = board
            self._pending_placement = None
            self._pending_count = 0
            return board, True, "awal"

        # Posisi berubah: cari langkah legal yang menghasilkan penempatan baru.
        next_board = self._find_legal_move(placement)
        if next_board is not None:
            self.board = next_board
            self._pending_placement = None
            self._pending_count = 0
            self._invalid_placement = None
            return self.board, True, "langkah"

        # DOM kadang belum stabil saat animasi.  Tunggu satu pembacaan lagi
        # sebelum membangun ulang state.
        if placement == self._pending_placement:
            self._pending_count += 1
        else:
            self._pending_placement = placement
            self._pending_count = 1
        if self._pending_count < 2:
            return self.board, False, "menunggu"

        turn = self._choose_turn(snapshot)
        board = self._build(snapshot, turn)
        self._pending_placement = None
        self._pending_count = 0
        if board is None:
            self._invalid_placement = placement
            self.board = None
            logger.warning("Gagal menyusun ulang FEN dari papan; menunggu posisi lain")
            return None, True, "tidak valid"

        self._invalid_placement = None
        self.board = board
        return board, True, "susun ulang"

    def _find_legal_move(self, placement: str) -> chess.Board | None:
        if self.board is None:
            return None
        for move in self.board.legal_moves:
            candidate = self.board.copy(stack=False)
            candidate.push(move)
            if candidate.board_fen() == placement:
                return candidate
        return None

    # ------------------------------------------------------------------
    # Penyusunan FEN / tebakan metadata
    # ------------------------------------------------------------------
    def _choose_turn(self, snapshot: BoardSnapshot) -> str | None:
        if self.turn_override != "auto":
            return self.turn_override
        if snapshot.turn in ("white", "black"):
            return snapshot.turn

        placement = pieces_to_placement(snapshot.pieces)
        if placement == chess.STARTING_BOARD_FEN:
            return "white"

        if self.board is not None:
            mover = _infer_moved_color(board_pieces(self.board), snapshot.pieces)
            if mover:
                return _opposite(mover)

        if snapshot.last_move:
            destination = snapshot.last_move[1]
            code = snapshot.pieces.get(destination)
            if code:
                return "black" if code.isupper() else "white"

        if self.board is not None:
            # Sebuah langkah pasti terjadi; jika metadata hilang, giliran
            # biasanya berpindah dari state terakhir.
            return "white" if self.board.turn == chess.BLACK else "black"

        return None

    def _build(self, snapshot: BoardSnapshot, turn_hint: str | None) -> chess.Board | None:
        pieces = snapshot.pieces
        if pieces_to_placement(pieces) == chess.STARTING_BOARD_FEN:
            board = chess.Board()
            if self.turn_override == "white":
                board.turn = chess.WHITE
            elif self.turn_override == "black":
                board.turn = chess.BLACK
            elif turn_hint == "white":
                board.turn = chess.WHITE
            elif turn_hint == "black":
                board.turn = chess.BLACK
            return board if board.is_valid() else None

        white_kings = sum(1 for code in pieces.values() if code == "K")
        black_kings = sum(1 for code in pieces.values() if code == "k")
        if white_kings != 1 or black_kings != 1:
            return None

        board = chess.Board(None)  # papan kosong
        for square_name, code in pieces.items():
            try:
                square = chess.parse_square(square_name)
                piece = chess.Piece.from_symbol(code)
            except ValueError:
                return None
            board.set_piece_at(square, piece)

        board.ep_square = None
        board.halfmove_clock = 0
        board.fullmove_number = 1
        board.castling_rights = self._infer_castling(board)

        candidates: list[bool] = []
        if self.turn_override in ("white", "black"):
            candidates.append(self.turn_override == "white")
        if turn_hint in ("white", "black"):
            candidates.append(turn_hint == "white")
        candidates.extend((chess.WHITE, chess.BLACK))

        tried: set[bool] = set()
        for turn in candidates:
            if turn in tried:
                continue
            tried.add(turn)
            board.turn = turn
            board.clear_stack()
            if board.is_valid():
                return board
        return None

    @staticmethod
    def _infer_castling(board: chess.Board) -> int:
        """Beri hak rok hanya jika raja & benteng ada di petak asalnya."""

        rights = 0
        white_king = chess.Piece(chess.KING, chess.WHITE)
        black_king = chess.Piece(chess.KING, chess.BLACK)
        white_rook = chess.Piece(chess.ROOK, chess.WHITE)
        black_rook = chess.Piece(chess.ROOK, chess.BLACK)

        if board.piece_at(chess.E1) == white_king:
            if board.piece_at(chess.H1) == white_rook:
                rights |= chess.BB_H1
            if board.piece_at(chess.A1) == white_rook:
                rights |= chess.BB_A1
        if board.piece_at(chess.E8) == black_king:
            if board.piece_at(chess.H8) == black_rook:
                rights |= chess.BB_H8
            if board.piece_at(chess.A8) == black_rook:
                rights |= chess.BB_A8
        return rights
