# Postgres operator: questions and the options taken

1. The brief asks for MinIO on the stand, but Docker Hub and quay.io no longer
   serve `minio/minio` images (pull access denied for every tag tried on
   29.12.2026). Options: build MinIO from source, use another S3 server, or use
   the Bitnami MinIO build that is still published as
   `bitnamilegacy/minio:2025.4.22`. [chosen] `bitnamilegacy/minio:2025.4.22`:
   it is MinIO and needs no build.

2. `spec.storage` was a string enum with the single value `emptyDir`. Durable
   storage needs size, class and reclaim policy. Options: keep the string and
   add sibling fields, or turn `spec.storage` into an object. [chosen] An
   object (`size`, `storageClass`, `reclaimPolicy`); a manifest that still says
   `storage: emptyDir` no longer validates, and there is no emptyDir mode.

3. Scheduled backups need the cron parser of `operators/cronjob.amae`. Moving
   it out of that file would collide with the parallel CronJob branch.
   [chosen] The rituals are copied into `lib/cron.amae`, which the Postgres
   operator learns; `operators/cronjob.amae` is unchanged and can learn the
   library after its branch merges.

4. The stand already had `clusters.postgres.amae.io` from 21.11 with the old
   schema. [chosen] It was updated in place for the scenarios and put back to
   the saved original at the end; `backups.postgres.amae.io` was created with
   the label `amae.io/e2e=postgres` and deleted at the end.

5. The published image `ghcr.io/tym83/amae:latest` carries the old operator.
   [chosen] On the stand the operator ran as a local process built from this
   branch in the build pod, with `PG_NAMESPACE=pg-e2e-1` and
   `PG_LEASE_NAMESPACE=pg-e2e-1`.

6. `spec.primary` stays in the spec. [chosen] After an automatic failover the
   operator switches back to it, like CloudNativePG's target primary; a minor
   upgrade whose primary is `spec.primary` therefore switches over twice.
   Backup retention was not requested and is not implemented.
