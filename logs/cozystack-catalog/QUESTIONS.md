# Questions: the Cozystack catalog

## 1. Names of the images

The catalog artifact is `oci://ghcr.io/tym83/amae/amaenetes`, which is also
the natural name of a runtime image. ci.yml already publishes the runtime as
`ghcr.io/tym83/amae:latest`.

- a) reuse `ghcr.io/tym83/amae` from ci.yml in the charts (floating `latest`
  and SHA tags, unsigned)
- b) [chosen] publish.yml builds `ghcr.io/tym83/amae/runtime` and
  `ghcr.io/tym83/amae/web`, signed, with the release tag, and the charts pin
  both by tag and digest

## 2. Where the amaenetes application installs the scheduler

- a) into the tenant namespace of the management cluster: impossible, the
  scheduler needs cluster-wide roles and CRDs
- b) [chosen] into a tenant Kubernetes cluster, through
  `kubernetes-<cluster>-admin-kubeconfig` (`super-admin.svc`), as Cozystack
  addons do

## 3. The sandbox cluster

The stand (`kubernetes-stand` in tenant-tainted) already runs Amaenetes
installed with `kubectl apply -k`. The CRDs, ClusterRoles and the namespace
exist once per cluster, so the catalog cannot be installed there next to it.

- a) uninstall the kubectl installation on the stand first, then reinstall it
  after the sandbox run
- b) [chosen] a second, small tenant Kubernetes application for the sandbox
  run (sandbox-e2e.sh refuses a cluster with a non-Helm Amaenetes); removed
  after the run

## 4. Browser compilation

- a) a compile server next to the labs
- b) [chosen] everything in the browser: the compiler built with Emscripten,
  Clang and wasm-ld from YoWASP; evidence in marketplace/README.md
  ("How the labs run")
