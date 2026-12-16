# psql recipes

Connection settings are in the environment: run `psql` with no connection flags.

- Run SQL, unaligned and quiet: `psql -X -A -q -v ON_ERROR_STOP=1 -c "SELECT ..."`
- Several statements: `psql -X -v ON_ERROR_STOP=1 <<'SQL' ... SQL`
- Tables in a schema: `psql -X -c '\dt SCHEMA.*'`; views: `\dv SCHEMA.*`
- Columns, keys, indexes, constraints of a table: `psql -X -c '\d+ SCHEMA.TABLE'`
- Table and column comments (documentation): `\dt+ SCHEMA.*` and `\d+ SCHEMA.TABLE`
- Always qualify names with the schema (`SCHEMA.orders`), or start with
  `SET search_path TO SCHEMA;` in the same psql call.
- Writes are committed immediately (autocommit). Wrap multi-step changes in
  `BEGIN; ... COMMIT;` so a failure leaves nothing half done.
- Timestamps are `timestamptz`; compare with explicit UTC, e.g.
  `timestamptz '2026-01-01 00:00:00+00'`.
