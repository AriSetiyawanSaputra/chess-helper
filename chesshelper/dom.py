"""Pembaca DOM papan catur generik untuk chess.com, Lichess, dan papan sejenis."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# JavaScript yang dijalankan di halaman.  Fungsi ini sengaja dibuat mandiri
# (tanpa dependensi) supaya bisa dievaluasi di frame mana pun.
# ---------------------------------------------------------------------------
READ_BOARD_JS = r"""
(options) => {
  const opt = options || {};
  const BOARD_SELECTORS = [
    'wc-chess-board', 'cg-board', 'chess-board',
    '.board-b72b1w', '#board', '.board'
  ];
  const PIECE_SELECTOR = '.piece, piece';
  const BOARD_ATTR = 'data-chess-helper-board';

  const isVisible = (el, minSize) => {
    if (!el || !el.getBoundingClientRect) return false;
    try {
      const r = el.getBoundingClientRect();
      if (r.width < (minSize || 1) || r.height < (minSize || 1)) return false;
      const s = window.getComputedStyle(el);
      return s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
    } catch (e) {
      return false;
    }
  };

  const areaOf = (el) => {
    const r = el.getBoundingClientRect();
    return r.width * r.height;
  };

  function collectBoards() {
    const found = new Set();
    if (opt.boardSelector) {
      try {
        document.querySelectorAll(opt.boardSelector).forEach((el) => found.add(el));
      } catch (e) {}
    }
    for (const sel of BOARD_SELECTORS) {
      try {
        document.querySelectorAll(sel).forEach((el) => found.add(el));
      } catch (e) {}
    }
    document.querySelectorAll(PIECE_SELECTOR).forEach((piece) => {
      const board = piece.closest(
        'wc-chess-board, cg-board, chess-board, .board, .cg-wrap, #board'
      );
      if (board) found.add(board);
    });
    return [...found].filter((el) => isVisible(el, 80));
  }

  function findBoard() {
    const boards = collectBoards();
    if (!boards.length) return null;
    const withPieces = boards.filter((b) => b.querySelector(PIECE_SELECTOR));
    const pool = withPieces.length ? withPieces : boards;
    pool.sort((a, b) => areaOf(b) - areaOf(a));
    return pool[0] || null;
  }

  const board = findBoard();
  if (!board) {
    return {
      boardFound: false, pieces: [], orientation: 'white',
      turn: null, lastMove: null, rect: null
    };
  }

  // Tandai papan yang dipilih agar overlay SVG memakai elemen yang sama.
  document.querySelectorAll('[' + BOARD_ATTR + ']').forEach((el) => {
    if (el !== board) el.removeAttribute(BOARD_ATTR);
  });
  if (board.getAttribute(BOARD_ATTR) !== 'current') {
    board.setAttribute(BOARD_ATTR, 'current');
  }

  const boardRect = board.getBoundingClientRect();
  const classText = (el) =>
    el && el.getAttribute ? (el.getAttribute('class') || '').toLowerCase() : '';

  function detectOrientation() {
    if (opt.orientation === 'white' || opt.orientation === 'black') {
      return opt.orientation;
    }
    let node = board;
    for (let i = 0; node && i < 4; i += 1, node = node.parentElement) {
      const cls = ' ' + classText(node) + ' ';
      if (/\b(orientation-black|flipped|board-flipped|flip-board|black-perspective)\b/.test(cls)) {
        return 'black';
      }
      if (/\b(orientation-white|white-perspective)\b/.test(cls)) {
        return 'white';
      }
      if (node.getAttribute) {
        const data = (
          node.getAttribute('data-orientation') ||
          node.getAttribute('data-flipped') ||
          node.getAttribute('data-view') || ''
        ).toLowerCase();
        if (/black|true/.test(data)) return 'black';
        if (/white|false/.test(data)) return 'white';
      }
    }

    // Cadangan: label koordinat di kiri-atas.  "8" -> putih di bawah.
    const coordEls = board.querySelectorAll('[class*="coord"]');
    for (const el of coordEls) {
      const text = (el.textContent || '').trim();
      if (!/^[a-h1-8]$/.test(text)) continue;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) continue;
      const nearLeft = r.left < boardRect.left + boardRect.width * 0.18;
      const nearTop = r.top < boardRect.top + boardRect.height * 0.18;
      if (nearTop && /^[1-8]$/.test(text)) return text === '8' ? 'white' : 'black';
      if (nearLeft && /^[a-h]$/.test(text)) return text === 'a' ? 'white' : 'black';
    }
    return null;
  }

  function attrColor(el) {
    if (!el || !el.getAttribute) return null;
    for (const attr of ['data-turn', 'data-side-to-move', 'data-color']) {
      const value = (el.getAttribute(attr) || '').toLowerCase();
      if (/white|^w$/.test(value)) return 'white';
      if (/black|^b$/.test(value)) return 'black';
    }
    return null;
  }

  function colorFrom(el) {
    let node = el;
    for (let i = 0; node && i < 3; i += 1, node = node.parentElement) {
      const byAttr = attrColor(node);
      if (byAttr) return byAttr;
      const cls = ' ' + classText(node) + ' ';
      if (/\b(clock-white|rclock-white|turn-white|white-to-move|player-white|white-turn)\b/.test(cls)) {
        return 'white';
      }
      if (/\b(clock-black|rclock-black|turn-black|black-to-move|player-black|black-turn)\b/.test(cls)) {
        return 'black';
      }
      const tokens = classText(node).split(/\s+/);
      if (tokens.includes('white') && tokens.some((t) => /turn|clock/.test(t))) {
        return 'white';
      }
      if (tokens.includes('black') && tokens.some((t) => /turn|clock/.test(t))) {
        return 'black';
      }
    }
    // Kadang kelas warna ada di elemen anak dari penanda giliran.
    if (el.querySelectorAll) {
      const children = el.querySelectorAll(
        '.clock-white, .clock-black, .rclock-white, .rclock-black'
      );
      for (const child of children) {
        const cls = ' ' + classText(child) + ' ';
        if (/\b(clock-white|rclock-white)\b/.test(cls)) return 'white';
        if (/\b(clock-black|rclock-black)\b/.test(cls)) return 'black';
      }
    }
    return null;
  }

  function detectTurn() {
    const selectors = [
      '.clock-player-turn', '.rclock-turn', '.clock.running',
      '.rclock.running', '.clock-active', '.rclock-active',
      '[data-turn]', '.turn'
    ];
    for (const sel of selectors) {
      let els = [];
      try { els = [...document.querySelectorAll(sel)]; } catch (e) {}
      for (const el of els) {
        if (!isVisible(el, 1)) continue;
        const color = colorFrom(el);
        if (color) return color;
      }
    }
    for (const sel of ['.clock-white', '.clock-black', '.rclock-white', '.rclock-black']) {
      let els = [];
      try { els = [...document.querySelectorAll(sel)]; } catch (e) {}
      for (const el of els) {
        if (!isVisible(el, 1)) continue;
        if (
          el.matches('.clock-player-turn, .rclock-turn, .running, .clock-turn') ||
          el.querySelector('.clock-player-turn, .rclock-turn, .running, .clock-turn')
        ) {
          const color = colorFrom(el);
          if (color) return color;
        }
      }
    }
    return null;
  }

  function squareFromVisual(el) {
    const cellW = boardRect.width / 8;
    const cellH = boardRect.height / 8;
    if (cellW <= 0 || cellH <= 0) return null;
    let x = null;
    let y = null;
    let fromTransform = false;
    const style = el.getAttribute('style') || '';
    const match = style.match(
      /translate(?:3d)?\(\s*(-?\d+(?:\.\d+)?)px\s*,\s*(-?\d+(?:\.\d+)?)px/
    );
    if (match) {
      x = parseFloat(match[1]);
      y = parseFloat(match[2]);
      fromTransform = true;
    }
    let col;
    let row;
    if (fromTransform) {
      col = Math.round(x / cellW);
      row = Math.round(y / cellH);
    } else {
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return null;
      const cx = r.left + r.width / 2;
      const cy = r.top + r.height / 2;
      col = Math.round((cx - boardRect.left) / cellW - 0.5);
      row = Math.round((cy - boardRect.top) / cellH - 0.5);
    }
    if (col < 0 || col > 7 || row < 0 || row > 7) return null;
    if (orientation === 'black') {
      return String.fromCharCode(104 - col) + String(row + 1);
    }
    return String.fromCharCode(97 + col) + String(8 - row);
  }

  function squareFromElement(el, allowVisual) {
    for (const attr of ['data-square', 'data-sq']) {
      const value = (el.getAttribute(attr) || '').trim();
      if (/^[a-h][1-8]$/i.test(value)) return value.toLowerCase();
    }
    for (const cls of el.classList) {
      let m;
      if ((m = cls.match(/^square-([a-h])([1-8])$/i))) return (m[1] + m[2]).toLowerCase();
      if ((m = cls.match(/^square-([1-8])([1-8])$/))) {
        return String.fromCharCode(96 + parseInt(m[1], 10)) + m[2];
      }
      if ((m = cls.match(/^sq-?([a-h])([1-8])$/i))) return (m[1] + m[2]).toLowerCase();
      if (/^[a-h][1-8]$/i.test(cls)) return cls.toLowerCase();
    }
    if (allowVisual) return squareFromVisual(el);
    return null;
  }

  const NAME_TO_TYPE = {
    pawn: 'p', knight: 'n', bishop: 'b', rook: 'r', queen: 'q', king: 'k'
  };

  function pieceInfo(el) {
    let color = null;
    let type = null;
    const tokens = [...el.classList].map((c) => c.toLowerCase());
    const dataPiece = (
      el.getAttribute('data-piece') ||
      el.getAttribute('data-piece-type') || ''
    ).toLowerCase();
    if (dataPiece) tokens.push(...dataPiece.split(/[^a-z]+/));

    for (const token of tokens) {
      if (token === 'white' || token === 'light') color = 'white';
      else if (token === 'black' || token === 'dark') color = 'black';
      if (NAME_TO_TYPE[token]) type = NAME_TO_TYPE[token];

      let m = token.match(/^(?:piece[-_])?([wb])[-_]?([pnbrqk])$/);
      if (m) {
        color = m[1] === 'w' ? 'white' : 'black';
        type = m[2];
      }
      m = token.match(/^([wb])[-_](pawn|knight|bishop|rook|queen|king)$/);
      if (m) {
        color = m[1] === 'w' ? 'white' : 'black';
        type = NAME_TO_TYPE[m[2]];
      }
      m = token.match(/^(?:piece[-_])?(white|black)[-_](pawn|knight|bishop|rook|queen|king)$/);
      if (m) {
        color = m[1];
        type = NAME_TO_TYPE[m[2]];
      }
    }

    if (!color || !type) {
      const img = el.querySelector('img');
      const text = [
        img ? (img.getAttribute('src') || '') : '',
        img ? (img.getAttribute('alt') || '') : '',
        el.getAttribute('aria-label') || ''
      ].join(' ').toLowerCase();
      if (!color) {
        if (/\bwhite\b|[\/_-]w[._-]?[pnbrqk]\./.test(text)) color = 'white';
        else if (/\bblack\b|[\/_-]b[._-]?[pnbrqk]\./.test(text)) color = 'black';
      }
      if (!type) {
        for (const [name, letter] of Object.entries(NAME_TO_TYPE)) {
          if (text.includes(name)) { type = letter; break; }
        }
      }
    }

    if (!color || !type) return null;
    return { color, type };
  }

  function detectLastMove() {
    const squares = new Set();
    let els = [];
    try {
      els = [...board.querySelectorAll('.last-move, last-move, .lastMove')];
    } catch (e) {}
    for (const el of els) {
      const square = squareFromElement(el, true);
      if (square) squares.add(square);
    }
    if (squares.size === 2) return [...squares];

    const highlights = new Set();
    try {
      for (const el of board.querySelectorAll('.highlight')) {
        const square = squareFromElement(el, true);
        if (square) highlights.add(square);
      }
    } catch (e) {}
    if (highlights.size === 2) return [...highlights];
    return null;
  }

  const orientation = detectOrientation() || 'white';
  const turn = detectTurn();
  const lastMove = detectLastMove();

  const pieces = [];
  for (const el of board.querySelectorAll(PIECE_SELECTOR)) {
    if (!isVisible(el, 1)) continue;
    const info = pieceInfo(el);
    if (!info) continue;
    const square = squareFromElement(el, true);
    if (!square) continue;
    pieces.push({ square, color: info.color, type: info.type });
  }

  return {
    boardFound: true,
    orientation,
    turn,
    lastMove,
    pieces,
    rect: {
      left: boardRect.left,
      top: boardRect.top,
      width: boardRect.width,
      height: boardRect.height
    },
    url: location.href
  };
}
"""


@dataclass
class BoardSnapshot:
    """Potongan bidak yang sedang terlihat di papan."""

    pieces: dict[str, str]  # e4 -> "P" (putih besar, hitam kecil)
    orientation: str = "white"
    turn: str | None = None
    last_move: tuple[str, str] | None = None
    rect: dict[str, float] | None = None
    url: str | None = None
    duplicates: list[str] = field(default_factory=list)


_SQUARE_RE = re.compile(r"^[a-h][1-8]$")
_PIECE_TYPES = {"p", "n", "b", "r", "q", "k"}


def snapshot_from_payload(payload: Any, url: str | None = None) -> BoardSnapshot | None:
    """Konversi hasil JavaScript menjadi :class:`BoardSnapshot`."""

    if not isinstance(payload, dict) or not payload.get("boardFound"):
        return None

    orientation = payload.get("orientation")
    if orientation not in ("white", "black"):
        orientation = "white"

    turn = payload.get("turn")
    if turn not in ("white", "black"):
        turn = None

    last_move = None
    raw_last = payload.get("lastMove")
    if (
        isinstance(raw_last, (list, tuple))
        and len(raw_last) == 2
        and all(isinstance(s, str) and _SQUARE_RE.match(s) for s in raw_last)
    ):
        last_move = (raw_last[0].lower(), raw_last[1].lower())

    pieces: dict[str, str] = {}
    duplicates: list[str] = []
    raw_pieces = payload.get("pieces")
    if isinstance(raw_pieces, list):
        for item in raw_pieces:
            if not isinstance(item, dict):
                continue
            square = item.get("square")
            color = item.get("color")
            piece_type = item.get("type")
            if not isinstance(square, str):
                continue
            square = square.lower()
            if not _SQUARE_RE.match(square):
                continue
            if color not in ("white", "black"):
                continue
            if not isinstance(piece_type, str) or piece_type.lower() not in _PIECE_TYPES:
                continue
            if square in pieces:
                duplicates.append(square)
            code = piece_type.upper() if color == "white" else piece_type.lower()
            pieces[square] = code

    return BoardSnapshot(
        pieces=pieces,
        orientation=orientation,
        turn=turn,
        last_move=last_move,
        rect=payload.get("rect") if isinstance(payload.get("rect"), dict) else None,
        url=url or payload.get("url"),
        duplicates=duplicates,
    )


def read_snapshot(
    frame: Any,
    *,
    board_selector: str | None = None,
    orientation: str = "auto",
) -> BoardSnapshot | None:
    """Baca papan dari satu frame Playwright."""

    payload = frame.evaluate(
        READ_BOARD_JS,
        {"boardSelector": board_selector, "orientation": orientation},
    )
    return snapshot_from_payload(payload, url=getattr(frame, "url", None))


def find_snapshot(
    page: Any,
    *,
    preferred_frame: Any | None = None,
    board_selector: str | None = None,
    orientation: str = "auto",
) -> tuple[BoardSnapshot, Any] | None:
    """Cari papan di frame aktif, lalu frame lain di halaman yang sama."""

    frames: list[Any] = []
    if preferred_frame is not None:
        frames.append(preferred_frame)

    try:
        main_frame = page.main_frame
    except Exception:
        main_frame = None
    if main_frame is not None:
        frames.append(main_frame)

    try:
        for frame in page.frames:
            frames.append(frame)
    except Exception:
        pass

    seen: set[int] = set()
    for frame in frames:
        if frame is None or id(frame) in seen:
            continue
        seen.add(id(frame))
        try:
            snapshot = read_snapshot(
                frame,
                board_selector=board_selector,
                orientation=orientation,
            )
        except Exception:
            continue
        if snapshot is not None and snapshot.pieces:
            return snapshot, frame
    return None
