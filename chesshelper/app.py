"""Aplikasi utama: browser Playwright + pembaca papan + Stockfish + panah SVG."""

from __future__ import annotations

import argparse
import logging
import time
from pathlib import Path
from typing import Any

import chess
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from .dom import find_snapshot
from .engine import StockfishAnalyzer
from .overlay import INSTALL_OVERLAY_JS, clear_arrow, draw_arrows, install_overlay
from .tracker import BoardTracker

logger = logging.getLogger(__name__)

DEFAULT_URL = "https://lichess.org/analysis"
PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_ENGINE = PROJECT_DIR / "stockfish.exe"
DEFAULT_PROFILE = PROJECT_DIR / ".browser-profile"
EDGE_CHANNEL = "msedge"
STEALTH_INIT_SCRIPT = (
    "Object.defineProperty(navigator, 'webdriver', {get: () => undefined});"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chess_helper.py",
        description=(
            "Membaca papan catur di Chromium, menghitung 3 langkah terbaik "
            "dengan Stockfish, lalu menggambar panah berwarna di atas papan."
        ),
    )
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help=f"URL yang dibuka saat mulai (default: {DEFAULT_URL}).",
    )
    parser.add_argument(
        "--engine",
        default=str(DEFAULT_ENGINE),
        help="Path ke stockfish.exe (default: stockfish.exe di folder proyek).",
    )
    parser.add_argument(
        "--time",
        type=float,
        default=0.3,
        help="Batas waktu analisis Stockfish dalam detik (default: 0.3).",
    )
    parser.add_argument(
        "--threads",
        type=int,
        default=2,
        help="Jumlah thread Stockfish (default: 2).",
    )
    parser.add_argument(
        "--hash",
        type=int,
        default=128,
        help="Ukuran hash Stockfish dalam MB (default: 128).",
    )
    parser.add_argument(
        "--poll",
        type=float,
        default=0.12,
        help="Interval pembacaan DOM dalam detik (default: 0.12).",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=0.0,
        help="Berhenti otomatis setelah N detik; 0 = berjalan terus (default: 0).",
    )
    parser.add_argument(
        "--board",
        default=None,
        help=(
            "Selector CSS papan (opsional). Contoh: 'wc-chess-board' atau "
            "'#board'. Kosong = deteksi otomatis."
        ),
    )
    parser.add_argument(
        "--orientation",
        choices=("auto", "white", "black"),
        default="auto",
        help="Paksa orientasi papan bila deteksi otomatis keliru.",
    )
    parser.add_argument(
        "--turn",
        choices=("auto", "white", "black"),
        default="auto",
        help="Paksa giliran bila indikator giliran tidak terbaca.",
    )
    parser.add_argument(
        "--profile",
        default=str(DEFAULT_PROFILE),
        help="Folder profil Chromium agar login/cookie tersimpan.",
    )
    parser.add_argument(
        "--cdp-url",
        default=None,
        metavar="URL",
        help=(
            "Sambungkan ke Chrome/Chromium yang sudah berjalan lewat CDP, "
            "mis. http://127.0.0.1:9222. Jika diisi, profil dan URL awal "
            "tidak dipakai; aplikasi memantau tab Chess.com yang aktif."
        ),
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Jalankan Chromium tanpa jendela (berguna untuk pengujian).",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Tampilkan log debug.",
    )
    return parser


def _new_page(context: Any) -> Any:
    pages = [page for page in context.pages if not page.is_closed()]
    return pages[-1] if pages else context.new_page()


def _configure_page(page: Any) -> None:
    page.set_default_timeout(5000)
    page.set_default_navigation_timeout(60000)
    try:
        page.add_init_script(INSTALL_OVERLAY_JS)
    except Exception:
        logger.debug("Gagal memasang init script overlay", exc_info=True)


def _color_name(turn: bool) -> str:
    return "putih" if turn == chess.WHITE else "hitam"


def _page_is_visible(page: Any) -> bool:
    """True jika tab dilaporkan sebagai tab yang sedang aktif/terlihat."""
    try:
        return page.evaluate("() => document.visibilityState") == "visible"
    except Exception:
        return False


def _pick_initial_page(pages: list[Any]) -> Any:
    """Pilih tab Chess.com yang aktif, lalu tab terlihat, lalu tab terakhir."""
    if not pages:
        raise ValueError("Tidak ada tab yang bisa dipantau")
    chess_pages = [
        page for page in pages if "chess.com" in (page.url or "").lower()
    ]
    candidates = chess_pages or pages
    visible = [page for page in candidates if _page_is_visible(page)]
    return (visible or candidates)[-1]


def _persistent_launch_options(headless: bool) -> dict[str, Any]:
    """Opsi peluncuran Microsoft Edge dengan penanda otomatisasi disembunyikan.

    ``user_agent`` sengaja tidak diisi agar identitas User-Agent asli
    Microsoft Edge (termasuk saat headless) tidak ditimpa string Playwright.
    """
    args = ["--disable-blink-features=AutomationControlled"]
    if not headless:
        args.append("--start-maximized")
    return {
        "channel": EDGE_CHANNEL,
        "headless": headless,
        "no_viewport": True,
        "ignore_default_args": ["--enable-automation"],
        "args": args,
    }


def _apply_stealth(context: Any) -> None:
    """Pasang skrip anti-deteksi sebelum halaman/frame berikutnya dimuat."""
    try:
        context.add_init_script(STEALTH_INIT_SCRIPT)
    except Exception:
        logger.debug("Gagal memasang init script anti-deteksi", exc_info=True)


def _run_browser(args: argparse.Namespace, analyzer: StockfishAnalyzer) -> int:
    profile: Path | None = None
    if not args.cdp_url:
        profile = Path(args.profile).expanduser().resolve()
        profile.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as playwright:
        browser: Any | None = None
        context: Any | None = None
        try:
            if args.cdp_url:
                # Sambung ke Chrome yang sudah berjalan; jangan buka profil baru.
                browser = playwright.chromium.connect_over_cdp(args.cdp_url)
                pages = [
                    page
                    for ctx in browser.contexts
                    for page in ctx.pages
                    if not page.is_closed()
                ]
                if not pages:
                    print("Chrome tersambung, tetapi tidak ada tab yang bisa dipantau.")
                    print("Buka tab Chess.com terlebih dahulu, lalu jalankan ulang.")
                    try:
                        browser.close()
                    except Exception:
                        pass
                    return 2
                page = _pick_initial_page(pages)
                context = page.context
            else:
                context = playwright.chromium.launch_persistent_context(
                    str(profile),
                    **_persistent_launch_options(bool(args.headless)),
                )
                _apply_stealth(context)
                page = _new_page(context)
        except PlaywrightError as exc:
            if args.cdp_url:
                print(f"Gagal menyambung ke Chrome lewat CDP: {exc}")
                print(
                    "Pastikan Chrome dijalankan dengan "
                    "--remote-debugging-port=<port> dan --cdp-url benar, "
                    "mis. http://127.0.0.1:9222"
                )
            else:
                print(f"Gagal membuka Microsoft Edge: {exc}")
                print(
                    "Pastikan Microsoft Edge terpasang dan tidak ada proses lain "
                    "yang memakai folder profil. Alternatif: sambungkan ke "
                    "browser yang sudah berjalan dengan --cdp-url."
                )
            return 2

        try:
            _configure_page(page)
            active_page = page

            if args.cdp_url is None and args.url:
                try:
                    page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
                except PlaywrightError as exc:
                    print(f"Catatan: gagal membuka URL awal ({exc}).")
                    print("Silakan ketik alamat situs catur di jendela browser.")

            print()
            print("=" * 68)
            print(" Chess Helper - rekomendasi Stockfish real-time")
            print("=" * 68)
            if args.cdp_url:
                print(f" Browser  : Chrome via CDP ({args.cdp_url})")
                print(" Profil   : tidak dipakai (memakai browser yang sudah berjalan)")
                print(f" Tab awal : {page.url}")
                if args.url:
                    print(" URL awal : diabaikan pada mode CDP")
            else:
                print(
                    f" Browser  : Microsoft Edge "
                    f"({'headless' if args.headless else 'visible'})"
                )
                print(f" Profil   : {profile}")
            print(f" Engine   : {analyzer.engine_path}")
            print(
                f" Analisis : {analyzer.move_time:.2f} dtk | "
                f"{analyzer.threads} thread | MultiPV {analyzer.multipv}"
            )
            print(" Buka/pilih tab papan catur di jendela browser.")
            print(" Tiga panah kandidat muncul sendiri setiap posisi berubah.")
            print(" Tekan Ctrl+C di terminal untuk berhenti.")
            print("=" * 68)
            print()

            tracker = BoardTracker(turn_override=args.turn)
            active_frame: Any | None = None
            generation = 0
            current_fen: str | None = None
            arrows: list[tuple[str, str, int]] | None = None
            arrow_orientation: str | None = None
            last_board_seen = time.monotonic()
            last_page_scan = 0.0
            browser_closed = False

            started_at = time.monotonic()
            while not browser_closed:
                now = time.monotonic()
                if args.duration > 0 and now - started_at >= args.duration:
                    print("Batas durasi tercapai. Selesai.")
                    break

                if browser is not None:
                    try:
                        if not browser.is_connected():
                            print("Koneksi ke Chrome terputus. Selesai.")
                            break
                    except Exception:
                        print("Koneksi ke Chrome terputus. Selesai.")
                        break

                try:
                    pages = [p for p in context.pages if not p.is_closed()]
                except Exception:
                    pages = []
                if not pages:
                    print("Browser ditutup. Selesai.")
                    break

                if active_page is None or active_page.is_closed():
                    if active_frame is not None:
                        clear_arrow(active_frame)
                    active_page = pages[-1]
                    _configure_page(active_page)
                    tracker.reset()
                    active_frame = None
                    current_fen = None
                    arrows = None
                    arrow_orientation = None
                    generation += 1
                    last_board_seen = now

                snapshot = None
                hit = find_snapshot(
                    active_page,
                    preferred_frame=active_frame,
                    board_selector=args.board,
                    orientation=args.orientation,
                )

                if hit is not None:
                    snapshot, frame = hit
                    last_board_seen = now

                    if frame is not active_frame:
                        if active_frame is not None:
                            clear_arrow(active_frame)
                        active_frame = frame
                        arrows = None
                        arrow_orientation = None
                        install_overlay(frame)
                        # Paksa analisis ulang agar panah kembali setelah
                        # frame iframe dimuat ulang/navigasi.
                        if current_fen:
                            generation += 1
                            analyzer.submit(current_fen, generation)

                    board, changed, reason = tracker.update(snapshot)

                    if changed:
                        if board is None:
                            if active_frame is not None:
                                clear_arrow(active_frame)
                            arrows = None
                            arrow_orientation = None
                            generation += 1
                            current_fen = None
                            print("[papan] Posisi tidak valid; menunggu papan berikutnya.")
                        else:
                            generation += 1
                            current_fen = board.fen()
                            if active_frame is not None:
                                clear_arrow(active_frame)
                            arrows = None
                            arrow_orientation = None

                            print(
                                f"[posisi:{reason}] {current_fen} "
                                f"({_color_name(board.turn)} melangkah)"
                            )
                            if snapshot.duplicates:
                                logger.debug(
                                    "Petak ganda di DOM: %s", snapshot.duplicates
                                )

                            if board.is_game_over(claim_draw=False):
                                print("[status] Tidak ada langkah legal / permainan selesai.")
                            else:
                                analyzer.submit(current_fen, generation)

                    elif board is not None and snapshot is not None:
                        # Papan dibalik tanpa langkah: gambar ulang panah.
                        if (
                            arrows is not None
                            and arrow_orientation != snapshot.orientation
                            and draw_arrows(
                                active_frame,
                                arrows,
                                snapshot.orientation,
                                args.board,
                            )
                        ):
                            arrow_orientation = snapshot.orientation
                            print(
                                f"[panah] orientasi {snapshot.orientation}; "
                                f"gambar ulang {len(arrows)} panah"
                            )

                else:
                    if active_frame is not None:
                        clear_arrow(active_frame)
                        active_frame = None
                    arrows = None
                    arrow_orientation = None

                    # Jika tab saat ini tidak punya papan, cari tab lain yang
                    # punya papan (mis. game dibuka di tab baru).
                    if (
                        now - last_board_seen > 1.5
                        and now - last_page_scan > 1.5
                    ):
                        last_page_scan = now
                        for candidate in reversed(pages):
                            if candidate is active_page:
                                continue
                            other = find_snapshot(
                                candidate,
                                preferred_frame=None,
                                board_selector=args.board,
                                orientation=args.orientation,
                            )
                            if other is None:
                                continue
                            print("[browser] Beralih ke tab yang memiliki papan.")
                            active_page = candidate
                            _configure_page(candidate)
                            active_frame = other[1]
                            tracker.reset()
                            current_fen = None
                            arrows = None
                            arrow_orientation = None
                            generation += 1
                            last_board_seen = now
                            install_overlay(active_frame)
                            break

                # Hasil analisis yang sudah selesai.
                for result in analyzer.poll():
                    if result.fatal:
                        print(f"[engine] {result.error}")
                        browser_closed = True
                        break
                    if result.error:
                        print(f"[engine] Analisis gagal: {result.error}")
                        continue
                    if (
                        result.version != generation
                        or result.fen != current_fen
                        or not result.candidates
                        or active_frame is None
                        or snapshot is None
                    ):
                        continue

                    candidate_arrows: list[tuple[str, str, int]] = []
                    labels: list[str] = []
                    for rank, candidate in enumerate(result.candidates[:3], 1):
                        try:
                            move = chess.Move.from_uci(candidate.move)
                        except ValueError:
                            continue
                        from_square = chess.square_name(move.from_square)
                        to_square = chess.square_name(move.to_square)
                        candidate_arrows.append(
                            (from_square, to_square, candidate.percentage)
                        )
                        if candidate.mate is not None:
                            score_label = f"M{candidate.mate}"
                        elif candidate.score_cp is not None:
                            score_label = f"{candidate.score_cp / 100:+.2f}"
                        else:
                            score_label = "?"
                        labels.append(
                            f"{rank}. {from_square}{to_square} "
                            f"{candidate.percentage}% ({score_label})"
                        )

                    if not candidate_arrows:
                        continue
                    if draw_arrows(
                        active_frame,
                        candidate_arrows,
                        snapshot.orientation,
                        args.board,
                    ):
                        arrows = candidate_arrows
                        arrow_orientation = snapshot.orientation
                        print("[panah] " + " | ".join(labels))
                    else:
                        logger.debug("Overlay tidak dapat digambar pada frame ini")

                try:
                    if not context.pages:
                        print("Browser ditutup. Selesai.")
                        break
                except Exception:
                    break

                time.sleep(max(0.05, args.poll))

            return 2 if browser_closed else 0
        except KeyboardInterrupt:
            print("\nDihentikan.")
            return 0
        finally:
            if browser is not None:
                try:
                    # Pada koneksi CDP ini hanya memutus Playwright; jendela
                    # Chrome milik pengguna tetap terbuka.
                    browser.close()
                except Exception:
                    pass
            elif context is not None:
                try:
                    context.close()
                except Exception:
                    pass


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.cdp_url is not None:
        args.cdp_url = args.cdp_url.strip() or None
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(levelname)s: %(message)s",
    )

    engine_path = Path(args.engine).expanduser()
    if not engine_path.is_absolute():
        engine_path = (Path.cwd() / engine_path).resolve()
    if not engine_path.exists():
        print(f"Stockfish tidak ditemukan: {engine_path}")
        return 2

    analyzer = StockfishAnalyzer(
        engine_path,
        move_time=args.time,
        threads=args.threads,
        hash_mb=args.hash,
    )
    analyzer.start()
    try:
        if not analyzer.ready.wait(timeout=30):
            print("Stockfish tidak merespons saat dimulai.")
            return 2
        if analyzer.fatal_error:
            print(analyzer.fatal_error)
            return 2
        return _run_browser(args, analyzer)
    finally:
        analyzer.close()
