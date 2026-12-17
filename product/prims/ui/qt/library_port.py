"""Narrow integration seam for library browsing reads (pure; no Qt import).

The current public facade offers name search, record/relation reads and
revision lists, but no listing of every record in a category, no relation
listing per record and no durable admission history. DATA-01A is designing
that read extension separately. Until its public contract is adopted through
the facade and the common service, this workspace uses ``UnavailableLibraryReads``,
which reports every browse capability as unavailable instead of inventing results.

Adopting DATA-01A later means providing another ``LibraryBrowse`` implementation
backed by the adopted public read and passing it to the main window. No page
code needs to change.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

#: Library categories shown in navigation and the catalog type keys each
#: one searches through the existing public candidate search.
CATEGORIES: dict[str, tuple[str, ...]] = {
    "samples": ("specimen",),
    "experiments": ("measurement_event", "experiment_attempt", "configuration_change", "observation"),
    "instruments": ("instrument",),
    "records": (),
}


@dataclass(frozen=True)
class BrowseCapability:
    available: bool
    reason_key: str


class LibraryBrowse(Protocol):
    def category_listing(self, category: str) -> BrowseCapability: ...

    def relationship_listing(self) -> BrowseCapability: ...

    def related_items(self) -> BrowseCapability: ...


class UnavailableLibraryReads:
    """Current state: no public browse read exists, so nothing is listed."""

    def category_listing(self, category: str) -> BrowseCapability:
        return BrowseCapability(False, "lib.browse.unavailable")

    def relationship_listing(self) -> BrowseCapability:
        return BrowseCapability(False, "lib.relationships.unavailable")

    def related_items(self) -> BrowseCapability:
        return BrowseCapability(False, "lib.detail.links_unavailable")


def type_keys_for(category: str, catalog_types: tuple[str, ...] | None = None) -> list | None:
    """Type keys to filter a name search; None searches every type."""
    keys = CATEGORIES.get(category, ())
    if not keys:
        return None
    if catalog_types:
        present = [k for k in keys if k in catalog_types]
        return present or list(keys)
    return list(keys)
