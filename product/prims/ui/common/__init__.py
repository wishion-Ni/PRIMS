"""Toolkit-neutral WP06 application coordination (session-local, no store access)."""

from .controller import ControllerResult, WorkspaceController
from .errors import UserError, WorkspaceError, sanitize_error
from .feedback import FeedbackSession
from .scenarios import ScenarioDescriptor, SyntheticScenarioDriver
from .service import WorkspaceService
from .worker import ServiceWorker, WorkerResult

__all__ = [
    "ControllerResult", "FeedbackSession", "ScenarioDescriptor", "ServiceWorker",
    "SyntheticScenarioDriver", "UserError", "WorkerResult", "WorkspaceController",
    "WorkspaceError", "WorkspaceService", "sanitize_error",
]
