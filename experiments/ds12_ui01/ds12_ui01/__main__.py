"""Launch the spike window: ``python -X utf8 -m ds12_ui01`` (from the experiment folder)."""

import sys

from PySide6.QtWidgets import QApplication

from .service import MockReviewService
from .ui import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    win = MainWindow(MockReviewService())
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
