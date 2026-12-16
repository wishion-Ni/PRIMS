"""Bounded WP06 application entry point.

The production application receives an already configured controller.  A
test-only DEV launcher under ``product/tests/wp06`` supplies the synthetic store,
scenario driver and controller; it is never imported by this module.
"""

from __future__ import annotations

from typing import Any


def launch(controller: Any, *, root: Any = None, auto_close_ms: int | None = None) -> Any:
    """Launch the Tk validation workspace on the GUI thread and return the app."""
    from prims.ui.tk.app import TkWorkspaceApp

    app = TkWorkspaceApp(controller, root=root)
    app.run(auto_close_ms=auto_close_ms)
    return app


__all__ = ["launch"]
