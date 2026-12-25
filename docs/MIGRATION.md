# Migration plan

The existing TrueNAS application is the source of truth. No application code has been migrated yet.

1. Identify source directory, container configuration and persistent mounts.
2. Back up source, configuration and persistent data locally.
3. Stage a clean copy of source outside the live deployment.
4. Review every staged file and scan for secrets, private artwork, internal addresses and credentials. Do not upload these to the public repository.
5. Import source and document dependencies and deployment configuration with placeholders.
6. Test a separate deployment before changing production.
7. Tag a verified baseline and document rollback.

Do not reboot or change GPU allocation during migration.
