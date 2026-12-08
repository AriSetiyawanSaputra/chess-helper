"""Worker Stockfish di thread terpisah agar UI/pembacaan papan tetap responsif."""

from __future__ import annotations

import logging
import math
import queue
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import chess
import chess.engine

logger = logging.getLogger(__name__)

MULTIPV = 3
DEFAULT_TEMPERATURE = 80.0  # centipawn; kalibrasi softmax antar kandidat
MATE_BASE = 1000
MATE_DISTANCE_STEP = 10


@dataclass(frozen=True)
class Candidate:
    """Satu kandidat langkah dari Stockfish."""

    move: str
    percentage: int
    score_cp: int | None = None
    mate: int | None = None
    pv: tuple[str, ...] = ()


@dataclass
class AnalysisResult:
    version: int
    fen: str
    candidates: list[Candidate] = field(default_factory=list)
    error: str | None = None
    fatal: bool = False

    @property
    def best_move(self) -> str | None:
        return self.candidates[0].move if self.candidates else None


def score_to_quality(score: chess.engine.PovScore | None) -> int:
    """Ubah skor engine menjadi angka kualitas dari sudut pandang pemain.

    Skor biasa memakai centipawn.  Skor mate dipetakan ke nilai besar dengan
    jarak mate sebagai pembeda: mate lebih cepat bernilai lebih tinggi.
    """

    if score is None:
        return 0
    relative = score.relative
    if relative.is_mate():
        mate = relative.mate()
        if mate is None:
            return 0
        sign = 1 if mate > 0 else -1
        distance = min(abs(mate), 50)
        return sign * (MATE_BASE + (50 - distance) * MATE_DISTANCE_STEP)
    cp = relative.score(mate_score=MATE_BASE)
    return int(cp) if cp is not None else 0


def percentages_from_scores(
    scores: Sequence[int],
    temperature: float = DEFAULT_TEMPERATURE,
) -> list[int]:
    """Softmax terkalibrasi skor kandidat -> persentase bulat (jumlah 100).

    Perbedaan 80 centipawn dianggap satu satuan suhu.  Hasil selalu diurutkan
    menurun jika ``scores`` diurutkan menurun, dan menggunakan metode sisa
    terbesar agar totalnya tepat 100%.
    """

    if not scores:
        return []
    if len(scores) == 1:
        return [100]

    temp = max(1.0, float(temperature))
    best = max(scores)
    weights = [math.exp((float(score) - best) / temp) for score in scores]
    total = sum(weights)
    if total <= 0:
        return [100] + [0] * (len(scores) - 1)

    raw = [100.0 * weight / total for weight in weights]
    percentages = [int(math.floor(value)) for value in raw]
    remainder = 100 - sum(percentages)
    if remainder > 0:
        order = sorted(
            range(len(raw)),
            key=lambda index: (raw[index] - percentages[index], raw[index]),
            reverse=True,
        )
        for index in order[:remainder]:
            percentages[index] += 1
    return percentages


class StockfishAnalyzer(threading.Thread):
    """Antrean satu posisi terbaru + analisis MultiPV berbatas waktu."""

    def __init__(
        self,
        engine_path: str | Path,
        move_time: float = 0.3,
        threads: int = 2,
        hash_mb: int = 128,
        multipv: int = MULTIPV,
    ) -> None:
        super().__init__(name="stockfish-analyzer", daemon=True)
        self.engine_path = Path(engine_path).resolve()
        self.move_time = max(0.05, float(move_time))
        self.threads = max(1, int(threads))
        self.hash_mb = max(16, int(hash_mb))
        self.multipv = max(1, int(multipv))

        self._requests: queue.Queue[tuple[int, str] | None] = queue.Queue(maxsize=1)
        self._results: queue.Queue[AnalysisResult] = queue.Queue()
        self._stop_event = threading.Event()
        self.ready = threading.Event()
        self.fatal_error: str | None = None

    # ------------------------------------------------------------------
    def run(self) -> None:
        engine: chess.engine.SimpleEngine | None = None
        try:
            engine = chess.engine.SimpleEngine.popen_uci(str(self.engine_path))
            try:
                engine.configure(
                    {
                        "Threads": self.threads,
                        "Hash": self.hash_mb,
                    }
                )
            except chess.engine.EngineError:
                logger.debug("Engine tidak mendukung opsi Threads/Hash")
            # MultiPV dikelola oleh python-chess lewat parameter ``multipv``
            # pada ``analyse()``; menyetelnya di configure() akan ditolak.

            self.ready.set()
            logger.info(
                "Stockfish siap (%s, %d thread, %d MB hash, MultiPV %d)",
                engine.id.get("name", "Stockfish"),
                self.threads,
                self.hash_mb,
                self.multipv,
            )

            while not self._stop_event.is_set():
                try:
                    item = self._requests.get(timeout=0.2)
                except queue.Empty:
                    continue
                if item is None:
                    break

                # Buang permintaan lama; hanya posisi terbaru yang penting.
                while True:
                    try:
                        newer = self._requests.get_nowait()
                    except queue.Empty:
                        break
                    if newer is None:
                        item = None
                        break
                    item = newer
                if item is None:
                    break

                version, fen = item
                try:
                    board = chess.Board(fen)
                    infos = engine.analyse(
                        board,
                        chess.engine.Limit(time=self.move_time),
                        multipv=self.multipv,
                    )
                    if isinstance(infos, dict):
                        infos = [infos]
                    candidates = self._candidates_from_infos(infos)
                    self._results.put(
                        AnalysisResult(
                            version=version,
                            fen=fen,
                            candidates=candidates,
                        )
                    )
                except chess.engine.EngineTerminatedError as exc:
                    self._results.put(
                        AnalysisResult(
                            version=version,
                            fen=fen,
                            error=f"Stockfish berhenti: {exc}",
                            fatal=True,
                        )
                    )
                    break
                except Exception as exc:  # noqa: BLE001 - hasilkan error, jangan matikan app
                    logger.exception("Analisis Stockfish gagal")
                    self._results.put(
                        AnalysisResult(version=version, fen=fen, error=str(exc))
                    )
        except Exception as exc:  # noqa: BLE001
            self.fatal_error = f"Stockfish gagal dimulai: {exc}"
            logger.error(self.fatal_error)
            self._results.put(
                AnalysisResult(version=-1, fen="", error=self.fatal_error, fatal=True)
            )
        finally:
            self.ready.set()
            if engine is not None:
                try:
                    engine.quit()
                except Exception:
                    pass

    def _candidates_from_infos(self, infos: list[dict[str, Any]]) -> list[Candidate]:
        parsed: list[dict[str, Any]] = []
        seen: set[str] = set()
        for info in infos:
            pv = info.get("pv") or []
            if not pv or not isinstance(pv[0], chess.Move):
                continue
            move = pv[0]
            if move.uci() in seen:
                continue
            seen.add(move.uci())

            score = info.get("score")
            relative = score.relative if score is not None else None
            mate = relative.mate() if relative is not None and relative.is_mate() else None
            score_cp = None
            if relative is not None and mate is None:
                score_cp = relative.score(mate_score=MATE_BASE)
            parsed.append(
                {
                    "move": move.uci(),
                    "quality": score_to_quality(score),
                    "score_cp": score_cp,
                    "mate": mate,
                    "pv": tuple(move.uci() for move in pv),
                }
            )

        parsed.sort(key=lambda item: item["quality"], reverse=True)
        parsed = parsed[: max(1, self.multipv)]
        percentages = percentages_from_scores(
            [int(item["quality"]) for item in parsed]
        )
        return [
            Candidate(
                move=item["move"],
                percentage=percentages[index],
                score_cp=item["score_cp"],
                mate=item["mate"],
                pv=item["pv"],
            )
            for index, item in enumerate(parsed)
        ]

    # ------------------------------------------------------------------
    def submit(self, fen: str, version: int) -> None:
        """Kirim posisi terbaru; permintaan yang belum diproses diganti."""

        while True:
            try:
                self._requests.get_nowait()
            except queue.Empty:
                break
        try:
            self._requests.put_nowait((version, fen))
        except queue.Full:
            pass

    def poll(self) -> list[AnalysisResult]:
        results: list[AnalysisResult] = []
        while True:
            try:
                results.append(self._results.get_nowait())
            except queue.Empty:
                return results

    def close(self) -> None:
        self._stop_event.set()
        while True:
            try:
                self._requests.get_nowait()
            except queue.Empty:
                break
        try:
            self._requests.put_nowait(None)
        except queue.Full:
            pass
        self.join(timeout=5.0)
