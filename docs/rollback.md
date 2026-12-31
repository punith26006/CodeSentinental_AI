# Rollback

Keep the previous image digest and private Compose settings. Pause review submissions, drain or stop the worker, and preserve database and artifact volumes. Verify the previous image supports the active schema before you switch the image reference and restart the API and worker. Check HTTPS, readiness, scoped access, and an older job before accepting submissions again.

For an incompatible schema, restore a tested backup into a new approved database, validate it, then switch the connection. Migration downgrade for the initial schema drops application tables. Use a disposable database to test that route, and take a consistent backup before an approved production migration.

The local verification restarted the worker and replayed the smoke workflow against the same database. The job ID and report survived. A separate empty test database passed migration upgrade, downgrade, and re-upgrade. The public deployment rollback remains documented. Stop the local stack without deleting volumes.
