"""Overlay SVG transparan untuk 3 panah kandidat langkah Stockfish."""

from __future__ import annotations

from typing import Any

# Dipasang sekali per dokumen (juga lewat add_init_script).  Overlay mengikuti
# posisi papan setiap frame, sehingga tetap tepat saat halaman di-scroll atau
# di-resize.  Seluruh elemen memakai pointer-events: none.
INSTALL_OVERLAY_JS = r"""
(() => {
  if (window.__chessHelperOverlay) return;

  const SVG_ID = '__chess_helper_arrow__';
  const BOARD_ATTR = 'data-chess-helper-board';
  const NS = 'http://www.w3.org/2000/svg';
  const MAX_ARROWS = 3;
  const state = {
    arrows: [],
    orientation: 'white',
    boardSelector: null,
    visible: false
  };
  let svg = null;

  // Gaya per peringkat kandidat: 1 = terbaik (paling tebal/atas).
  const RANKS = [
    { stroke: '#00d2ff', width: 0.20, headLength: 0.42, headHalf: 0.23,
      opacity: 0.9, dotRadius: 0.13 },
    { stroke: '#ffd000', width: 0.15, headLength: 0.35, headHalf: 0.19,
      opacity: 0.8, dotRadius: 0.11 },
    { stroke: '#ff5e5e', width: 0.11, headLength: 0.29, headHalf: 0.16,
      opacity: 0.65, dotRadius: 0.09 }
  ];
  const BADGE_FILL = 'rgba(15, 23, 42, 0.88)';

  function isVisible(el) {
    if (!el || !el.getBoundingClientRect) return false;
    try {
      const r = el.getBoundingClientRect();
      const s = window.getComputedStyle(el);
      return r.width >= 60 && r.height >= 60 &&
        s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
    } catch (e) {
      return false;
    }
  }

  function areaOf(el) {
    const r = el.getBoundingClientRect();
    return r.width * r.height;
  }

  function fallbackBoards() {
    const found = new Set();
    for (const sel of [
      'wc-chess-board', 'cg-board', 'chess-board',
      '.board-b72b1w', '#board', '.board'
    ]) {
      try {
        document.querySelectorAll(sel).forEach((el) => found.add(el));
      } catch (e) {}
    }
    document.querySelectorAll('.piece, piece').forEach((piece) => {
      const board = piece.closest(
        'wc-chess-board, cg-board, chess-board, .board, .cg-wrap, #board'
      );
      if (board) found.add(board);
    });
    return [...found].filter(isVisible);
  }

  function findBoard() {
    if (state.boardSelector) {
      try {
        const el = document.querySelector(state.boardSelector);
        if (el && isVisible(el)) return el;
      } catch (e) {}
    }
    const marked = document.querySelector('[' + BOARD_ATTR + '="current"]');
    if (marked && isVisible(marked)) return marked;
    const boards = fallbackBoards();
    if (!boards.length) return null;
    boards.sort((a, b) => areaOf(b) - areaOf(a));
    return boards[0] || null;
  }

  function ensureSvg() {
    if (svg && svg.isConnected) return svg;
    svg = document.getElementById(SVG_ID);
    if (!svg) {
      svg = document.createElementNS(NS, 'svg');
      svg.id = SVG_ID;
    }
    svg.setAttribute('xmlns', NS);
    svg.setAttribute('aria-hidden', 'true');
    const style = svg.style;
    style.position = 'fixed';
    style.left = '0px';
    style.top = '0px';
    style.width = '0px';
    style.height = '0px';
    style.zIndex = '2147483647';
    style.pointerEvents = 'none';
    style.background = 'transparent';
    style.overflow = 'visible';
    style.display = 'none';
    style.filter = 'drop-shadow(0 1px 2px rgba(0,0,0,.45))';
    if (!svg.isConnected) {
      (document.body || document.documentElement).appendChild(svg);
    }
    return svg;
  }

  function clearSvg(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  const SQUARE_RE = /^[a-h][1-8]$/;

  // Pusat petak: (col + 0.5, row + 0.5) pada koordinat papan 0..8.
  function pointFor(square, orientation) {
    if (typeof square !== 'string' || !SQUARE_RE.test(square)) return null;
    const file = square.charCodeAt(0) - 97;
    const rank = parseInt(square.slice(1), 10) - 1;
    const col = orientation === 'black' ? 7 - file : file;
    const row = orientation === 'black' ? rank : 7 - rank;
    return [col + 0.5, row + 0.5];
  }

  // Gerakan kuda: lurus 2 petak lalu berbelok 90 derajat 1 petak.
  function knightCorner(start, end) {
    const dx = end[0] - start[0];
    const dy = end[1] - start[1];
    const ax = Math.abs(dx);
    const ay = Math.abs(dy);
    if (ax === 2 && ay === 1) return [end[0], start[1]];
    if (ax === 1 && ay === 2) return [start[0], end[1]];
    return null;
  }

  function fmt(value) {
    return Number(value).toFixed(4);
  }

  function addBadge(group, end, percentage, style) {
    if (typeof percentage !== 'number' || !isFinite(percentage)) return;
    const label = Math.round(percentage) + '%';
    const width = 0.16 + label.length * 0.102;
    const height = 0.30;
    // Tepat di atas petak tujuan (dijepit agar tetap di dalam papan).
    const cx = end[0];
    const cy = Math.max(height / 2 + 0.01, end[1] - 0.5 - height / 2 - 0.06);

    const rect = document.createElementNS(NS, 'rect');
    rect.setAttribute('x', fmt(cx - width / 2));
    rect.setAttribute('y', fmt(cy - height / 2));
    rect.setAttribute('width', fmt(width));
    rect.setAttribute('height', fmt(height));
    rect.setAttribute('rx', '0.085');
    rect.setAttribute('fill', BADGE_FILL);
    rect.setAttribute('pointer-events', 'none');
    rect.setAttribute('data-badge', '1');
    group.appendChild(rect);

    const text = document.createElementNS(NS, 'text');
    text.setAttribute('x', fmt(cx));
    text.setAttribute('y', fmt(cy));
    text.setAttribute('fill', style.stroke);
    text.setAttribute('font-size', '0.21');
    text.setAttribute('font-family', 'system-ui, sans-serif');
    text.setAttribute('font-weight', '700');
    text.setAttribute('text-anchor', 'middle');
    text.setAttribute('dominant-baseline', 'central');
    text.setAttribute('pointer-events', 'none');
    text.textContent = label;
    group.appendChild(text);
  }

  function drawArrow(node, arrow, orientation, index) {
    const start = pointFor(arrow.from, orientation);
    const end = pointFor(arrow.to, orientation);
    if (!start || !end) return;

    const style = RANKS[index] || RANKS[RANKS.length - 1];
    const corner = knightCorner(start, end);

    // Arah ujung panah dihitung dari segmen terakhir (penting untuk kuda).
    const tail = corner || start;
    let dx = end[0] - tail[0];
    let dy = end[1] - tail[1];
    let length = Math.hypot(dx, dy);
    if (length < 0.01) return;
    const ux = dx / length;
    const uy = dy / length;

    const baseX = end[0] - ux * style.headLength;
    const baseY = end[1] - uy * style.headLength;
    const px = -uy;
    const py = ux;

    const group = document.createElementNS(NS, 'g');
    group.setAttribute('data-rank', String(index + 1));
    group.setAttribute('data-from', arrow.from);
    group.setAttribute('data-to', arrow.to);
    group.setAttribute('data-color', style.stroke);
    group.setAttribute('pointer-events', 'none');

    // Badan panah: garis lurus, atau siku L untuk kuda.
    const points = [start];
    if (corner) points.push(corner);
    points.push([baseX, baseY]);

    const polyline = document.createElementNS(NS, 'polyline');
    polyline.setAttribute(
      'points',
      points.map((point) => fmt(point[0]) + ',' + fmt(point[1])).join(' ')
    );
    polyline.setAttribute('fill', 'none');
    polyline.setAttribute('stroke', style.stroke);
    polyline.setAttribute('stroke-width', String(style.width));
    polyline.setAttribute('stroke-linecap', 'round');
    polyline.setAttribute('stroke-linejoin', 'round');
    polyline.setAttribute('opacity', String(style.opacity));
    polyline.setAttribute('pointer-events', 'none');
    group.appendChild(polyline);

    // Ujung panah tepat di titik tengah petak tujuan.
    const head = document.createElementNS(NS, 'polygon');
    head.setAttribute(
      'points',
      [
        fmt(end[0]) + ',' + fmt(end[1]),
        fmt(baseX + px * style.headHalf) + ',' +
          fmt(baseY + py * style.headHalf),
        fmt(baseX - px * style.headHalf) + ',' +
          fmt(baseY - py * style.headHalf)
      ].join(' ')
    );
    head.setAttribute('fill', style.stroke);
    head.setAttribute('opacity', String(style.opacity));
    head.setAttribute('pointer-events', 'none');
    group.appendChild(head);

    // Pangkal panah tepat di titik tengah petak asal.
    const dot = document.createElementNS(NS, 'circle');
    dot.setAttribute('cx', fmt(start[0]));
    dot.setAttribute('cy', fmt(start[1]));
    dot.setAttribute('r', String(style.dotRadius));
    dot.setAttribute('fill', style.stroke);
    dot.setAttribute('opacity', String(style.opacity));
    dot.setAttribute('pointer-events', 'none');
    group.appendChild(dot);

    // Lencana persentase tidak ikut memudar bersama opasitas panah.
    addBadge(group, end, arrow.percentage, style);

    node.appendChild(group);
  }

  function drawGeometry(node) {
    clearSvg(node);
    // Urutan gambar: opsi 3 dulu, opsi 1 terakhir (terbaik di lapisan atas).
    for (let index = state.arrows.length - 1; index >= 0; index -= 1) {
      drawArrow(node, state.arrows[index], state.orientation, index);
    }
  }

  function geometryKey() {
    return state.orientation + '|' + JSON.stringify(state.arrows);
  }

  function render() {
    try {
      if (!state.visible || !state.arrows.length) {
        if (svg) svg.style.display = 'none';
      } else {
        const board = findBoard();
        if (!board) {
          if (svg) svg.style.display = 'none';
        } else {
          const rect = board.getBoundingClientRect();
          if (
            rect.width < 60 || rect.height < 60 ||
            rect.bottom < 0 || rect.right < 0 ||
            rect.top > window.innerHeight || rect.left > window.innerWidth
          ) {
            if (svg) svg.style.display = 'none';
          } else {
            const node = ensureSvg();
            node.style.display = 'block';
            node.style.left = rect.left + 'px';
            node.style.top = rect.top + 'px';
            node.style.width = rect.width + 'px';
            node.style.height = rect.height + 'px';
            node.setAttribute('viewBox', '0 0 8 8');
            node.setAttribute('preserveAspectRatio', 'none');
            const key = geometryKey();
            if (node.getAttribute('data-geometry-key') !== key) {
              drawGeometry(node);
              node.setAttribute('data-geometry-key', key);
            }
          }
        }
      }
    } catch (e) {
      // Overlay tidak boleh mengganggu halaman.
    }
    window.requestAnimationFrame(render);
  }

  function normalizeArrows(raw) {
    if (!Array.isArray(raw)) return [];
    const arrows = [];
    for (const item of raw) {
      if (!item || typeof item.from !== 'string' || typeof item.to !== 'string') {
        continue;
      }
      if (!SQUARE_RE.test(item.from) || !SQUARE_RE.test(item.to)) continue;
      if (item.from === item.to) continue;
      let percentage = null;
      if (typeof item.percentage === 'number' && isFinite(item.percentage)) {
        percentage = Math.max(0, Math.min(100, Math.round(item.percentage)));
      }
      arrows.push({ from: item.from, to: item.to, percentage: percentage });
      if (arrows.length >= MAX_ARROWS) break;
    }
    return arrows;
  }

  window.__chessHelperOverlay = {
    setArrows(data) {
      if (!data) return;
      const arrows = normalizeArrows(data.arrows);
      state.arrows = arrows;
      state.orientation = data.orientation === 'black' ? 'black' : 'white';
      state.visible = arrows.length > 0;
    },
    setArrow(data) {
      if (!data) return;
      this.setArrows({
        arrows: [{ from: data.from, to: data.to, percentage: data.percentage }],
        orientation: data.orientation
      });
    },
    clear() {
      state.visible = false;
      state.arrows = [];
    },
    setBoardSelector(selector) {
      state.boardSelector = selector || null;
    }
  };

  window.requestAnimationFrame(render);
})();
"""


SET_ARROWS_JS = r"""
(data) => {
  const overlay = window.__chessHelperOverlay;
  if (!overlay) return false;
  if (data.boardSelector) overlay.setBoardSelector(data.boardSelector);
  overlay.setArrows({
    arrows: data.arrows,
    orientation: data.orientation
  });
  return true;
}
"""

SET_ARROW_JS = r"""
(data) => {
  const overlay = window.__chessHelperOverlay;
  if (!overlay) return false;
  if (data.boardSelector) overlay.setBoardSelector(data.boardSelector);
  overlay.setArrow({
    from: data.from,
    to: data.to,
    percentage: data.percentage,
    orientation: data.orientation
  });
  return true;
}
"""

CLEAR_ARROW_JS = r"""
() => {
  if (window.__chessHelperOverlay) window.__chessHelperOverlay.clear();
}
"""


def install_overlay(frame: Any) -> bool:
    try:
        frame.evaluate(INSTALL_OVERLAY_JS)
        return True
    except Exception:
        return False


def draw_arrows(
    frame: Any,
    arrows: list[tuple[str, str, int]] | list[dict[str, Any]],
    orientation: str,
    board_selector: str | None = None,
) -> bool:
    """Gambar hingga 3 panah berurutan (indeks 0 = kandidat terbaik)."""

    payload: list[dict[str, Any]] = []
    for arrow in arrows:
        if isinstance(arrow, dict):
            from_square = arrow.get("from")
            to_square = arrow.get("to")
            percentage = arrow.get("percentage")
        else:
            from_square, to_square, *rest = arrow
            percentage = rest[0] if rest else None
        if not from_square or not to_square:
            continue
        payload.append(
            {
                "from": from_square,
                "to": to_square,
                "percentage": int(percentage) if percentage is not None else None,
            }
        )
        if len(payload) >= 3:
            break

    if not payload:
        clear_arrow(frame)
        return True

    data = {
        "arrows": payload,
        "orientation": "black" if orientation == "black" else "white",
        "boardSelector": board_selector,
    }
    for _ in range(2):
        try:
            ok = frame.evaluate(SET_ARROWS_JS, data)
        except Exception:
            return False
        if ok:
            return True
        if not install_overlay(frame):
            return False
    return False


def draw_arrow(
    frame: Any,
    from_square: str,
    to_square: str,
    orientation: str,
    board_selector: str | None = None,
    percentage: int | None = None,
) -> bool:
    """Kompatibilitas: gambar satu panah (tanpa badge bila persentase kosong)."""

    data = {
        "from": from_square,
        "to": to_square,
        "percentage": percentage,
        "orientation": "black" if orientation == "black" else "white",
        "boardSelector": board_selector,
    }
    for _ in range(2):
        try:
            ok = frame.evaluate(SET_ARROW_JS, data)
        except Exception:
            return False
        if ok:
            return True
        if not install_overlay(frame):
            return False
    return False


def clear_arrow(frame: Any) -> None:
    try:
        frame.evaluate(CLEAR_ARROW_JS)
    except Exception:
        pass
