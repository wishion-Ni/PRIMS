"""Canonical typed core (WP01 Stage A). Standard library only.

Modules:

- :mod:`.errors`      stable outward codes and typed outcomes;
- :mod:`.canonical`   ``prims.canonical/python-sorted-json/1``, strict bounded
                      parsing, domain-separated SHA-256;
- :mod:`.ids`         opaque identifiers and immutable revision references;
- :mod:`.pins`        PIN-01 canonical historical revision-set ``base``;
- :mod:`.bindings`    exact DS-10 binding preimages (authority/group/approval/
                      admission operation);
- :mod:`.text`        exact Unicode text, strict UTF-8, anchors;
- :mod:`.timeutil`    RFC 3339 with explicit offset (compare only, never rewrite);
- :mod:`.values`      DS-10 §2.3.1 typed values (Qty, TimeExpr, Unknown, ...);
- :mod:`.diagnostics` bounded privacy-safe diagnostic events.

Nothing in this package performs I/O except :mod:`.diagnostics` sinks.
"""
