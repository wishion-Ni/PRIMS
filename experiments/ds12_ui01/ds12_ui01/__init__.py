"""DS-12-UI01 bounded PySide6 Qt Widgets feasibility spike (throwaway, synthetic only).

Not product code. The widget layer talks only to the ``ReviewService`` protocol in
``service``; there is no SQLite or file-store access from any Qt module.
"""

__all__ = ["service", "models", "io_worker", "metrics", "ui"]
