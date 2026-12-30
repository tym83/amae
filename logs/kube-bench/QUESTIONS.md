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

5. The brief asks for both schedulers under the same conditions. With the
   stand kube-scheduler's own limits (500m CPU, 256Mi memory) Amaenetes was
   OOMKilled five times while reading about 380 pods (`bench/oom-256mi.json`
   in the evidence). [chosen] CPU stays at 500m for both; Amaenetes's memory
   limit is 1536Mi. The deployed `amaenetes-default` has no memory limit.

6. At 1000 pods Amaenetes binds about 1.4 pods/s, so one 5000-pod run would
   take about an hour. The first 5000-pod run (kube-scheduler, 250 fake nodes)
   OOMKilled the stand's kube-scheduler six times and kube-controller-manager
   seven times at their 256Mi limits, and the stand's endpoint timed out.
   Raising those limits means changing the tenant's control plane, which this
   task may not do. [chosen] The series was stopped after that run and the
   fake nodes reduced to 100; the comparison is three runs each at 1000 pods
   (plus one sampled run each for CPU and memory) and a steady-arrival series
   (one pod every 2 s, three runs each). The 5000-pod kube-scheduler run is
   reported with its OOM restarts.

7. `tests/helm_features_stand.py` stopped before its first scenario: the
   source ConfigMap is now larger than the 256 KiB last-applied annotation of
   client-side apply. [chosen] The runner applies server-side (commit on this
   branch; it changes a file under tests/, which the base CI refuses, as
   expected).

8. `tests/external_dns_stand.py` and `tests/helm_features_stand.py` record no
   screencast themselves. [chosen] Each run was wrapped in `asciinema rec`.

9. The relations scenario needs counsel to keep Relationships for the bench
   pods, and counsel follows only pods of the scheduler named `amaenetes`.
   [chosen] For that scenario the stand's `scheduler` and `counsel`
   Deployments ran the e4e9f94 image, and the pods chose `amaenetes`; both
   were put back to `ghcr.io/tym83/amae:latest` afterwards.
