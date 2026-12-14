# Backups and restoration

The pre-installation fingerprint manifest identifies existing files without copying sensitive configuration. It records that Omega did not exist before this release. Existing agent settings remain under their original owners.

1. Use `.\omega.ps1 queue` and resolve managed activity. Create a timestamped backup with `.\omega.ps1 backup`.
2. The command takes the dispatcher lock, uses the SQLite backup API, checks structural integrity and foreign keys, copies referenced protected blobs and configuration and writes a SHA-256 manifest last. Treat a directory without that final manifest as incomplete. Backup excludes application source, unrelated agent data and credentials.
3. Before restore, close all Omega invocations. Back up the current state independently. Check every backup hash against its manifest and confirm that the code matches the schema migration version. Preserve the whole existing state directory, including any WAL and shared-memory files, under a fresh dated name. Do the same for artifacts and configuration. Do not overwrite the only copy.
4. On the same Windows user profile create a clean state directory with the snapshot named omega.db. Restore matching artifacts and config. Run doctor, recover and inspect a known result before new work. A restored task might have produced effects since the backup. Reconcile externally before resuming.
5. To disable this isolated installation, stop invoking the launcher. No service, PATH edit or startup task was added. Retain the directory for inspection. Do not remove original skills, agent configurations or model blobs.

A snapshot does not reverse external actions. Separate operating-system backup is needed to protect the current-user encryption keys. Use an approved secure storage location for retained backups.
