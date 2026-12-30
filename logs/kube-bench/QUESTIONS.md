# Kube bench: questions and the options taken

1. The brief asks for the image to be built with kaniko on the stand "as before",
   but the earlier kaniko builds (external-dns, 29.12) used `--no-push`, so the
   image was never run. Main e4e9f94 has no CI image either (the `hosted` job
   failed, so `image` was skipped). Options: run the previous CI image, compile
   in init containers, or give kaniko a registry the nodes can pull from.
   [chosen] kaniko from the git context of e4e9f94 pushes to a `registry:2.8.3`
   in namespace kb-registry; a hostNetwork DaemonSet forwards 127.0.0.1:5055 on
   every node to it, and containerd pulls `localhost:5055/amae:e4e9f94` over
   plain HTTP because the host is localhost. The build ran `make test`
   (167 golden recordings passed) before the image was pushed.

2. The 02.12 run used namespace `conformance`; the brief requires the prefix
   `kb-`. [chosen] Same manifest with namespace `kb-conformance` and
   ClusterRoleBinding `kb-conformance`.

3. The existing stand runners (acme, cronjob, external-dns, helm) create their
   own namespaces (`acme-e2e-*`, `cron-e2e-*`, `xdns-e2e-*`, `helm-e2e-*`)
   and delete them at the end. Changing their prefix means editing files under
   tests/. [chosen] The runners are reused unchanged with their own prefixes and
   cleanup; only the namespaces this task creates by itself use `kb-`.

4. Postgres has no stand runner. [chosen] A short scenario in namespace kb-pg
   runs the operator from the kaniko image. As on 29.12, the stand's
   `clusters.postgres.amae.io` (21.11 schema) is updated in place for the run
   and the saved original is put back afterwards; `backups.postgres.amae.io` is
   created with the label `amae.io/e2e=kube-bench` and deleted.
