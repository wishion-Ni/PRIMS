# Integration fixtures (synthetic only)

These fixtures are test-only, synthetic, public-safe inputs for the bounded L1
joint integration tests and the developer demonstration. They do not add
production data, production definitions or a production catalog.

- `synthetic_note.json`: one deterministic synthetic source note and its metadata.
- `catalog_l1_integration.json`: a test-only catalog extending the installed
  DS-10 synthetic catalog with the deferred interval/actual-use shapes so the
  joint fail-closed boundary can be exercised. It is **not** a production
  catalog and does not implement D-03/IV-T interval semantics.

The canonical DS-10 synthetic catalog, proposal and receipt fixtures remain the
accepted shared fixtures under `product/fixtures/core/`.
