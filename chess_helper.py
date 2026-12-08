"""Entry point aplikasi.

Contoh:
    python chess_helper.py
    python chess_helper.py --url https://www.chess.com/play/computer
    python chess_helper.py --cdp-url http://127.0.0.1:9222
"""

from chesshelper.app import main

if __name__ == "__main__":
    raise SystemExit(main())
