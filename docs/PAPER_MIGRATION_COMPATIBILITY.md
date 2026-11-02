# PAPER migration compatibility

The upstream runtime migration keeps revision 002. The owner-account migration,
previously also numbered 002 on the local branch, is revision 006 after 005.

Before upgrading an existing installation, stop writers, back up the database,
and inspect both the Alembic revision and the actual tables. Test the upgrade on
a restored copy before using it on the working database.

- Fresh databases run the complete 001 through 006 chain.
- Upstream databases at 005 receive the owner tables at 006.
- Legacy owner databases at 002 keep their owner tables and records. Revision 006
  creates the missing runtime tables after applying upstream 003 through 005.
- Partial owner or runtime table sets stop the upgrade for manual reconciliation.
  Do not force a revision with alembic stamp to suppress the error.

Use alembic upgrade head only after verifying the restored copy. Downgrades remove
tables and are not a substitute for restoring a verified backup.

The owner accounting ledger is at /api/v1/paper/account/ledger. The runtime event
ledger remains at /api/v1/paper/ledger. Both require the configured owner's token.
