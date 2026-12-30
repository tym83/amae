[Русская версия](README.ru.md)

# Amaenetes: a pluggable catalog for Cozystack

This catalog brings Amae into Cozystack as external applications. A tenant can
install Amaenetes, the scheduler and operators written in Amae, into one of its
Kubernetes clusters, and can open the labs, where Amae is written and run in
the browser, and the handbook next to them.

The catalog follows the `cozymarketplace` design from `cozystack/community`
(`design-proposals/cozymarketplace` and `-supplementary`) and the layout of the
Forgotten Systems catalog in `tym83/paleocomputing`. Nothing is invented on top:
everything maps onto mechanics that Cozystack already has.

## What is here

```
index/amaenetes.yaml    meta-index entry for the repository
repos/amaenetes         the one repository of the catalog
tools/                  generators, image pinning, checks, the sandbox scenario
```

The repository `amae.amaenetes` holds five components:

| Component | In the catalog as | What it does |
|---|---|---|
| `amaenetes` | `Amaenetes` | installs the scheduler, its helpers and the operators into a tenant Kubernetes cluster |
| `amaenetes-components` | (not shown) | the chart `amaenetes` installs into that cluster |
| `amae-lab` | `AmaeLab` | the labs: six exercises on souls, meetings, the gift of the heart, fading memory, scars and letters |
| `amae-handbook` | `AmaeHandbook` | the README, the paradigm, the tutorial and the reference as web pages, in English and Russian |
| `amae-workbench` | `AmaeWorkbench` | orders the three applications above in one form |

An `ApplicationDefinition` is a cluster-scoped object, and another catalog
already has applications called `handbook` and `workbench`. So every name and
kind here carries the project's prefix (`amae-handbook`, `AmaeHandbook`), and
`tools/check.py` refuses a definition without it.

## Connecting the catalog

```
cozypkg tap oci://ghcr.io/tym83/amae/amaenetes:v0.1.1   # connect the repository
cozypkg add amae.amaenetes                              # make its applications available to tenants
```

Or by the short name through the meta-index:

```
cozypkg search --index index
cozypkg tap --index index amaenetes
```

The short name is pinned to the version in the entry, which is the one the
publishing workflow checked and signed. Nothing in this repository asks for
cluster-level trust, so `cozypkg add` needs no `--allow-privileged`.

## Where Amaenetes runs

Amaenetes is a scheduler with cluster-wide roles, CRDs and five controllers
that watch the whole cluster. A tenant of Cozystack does not own the
management cluster, so the `amaenetes` application never installs anything
into the tenant namespace. It renders one Flux `HelmRelease` whose
`kubeConfig` is the admin kubeconfig of a tenant Kubernetes cluster
(`kubernetes-<cluster>-admin-kubeconfig`, key `super-admin.svc`), the same
way Cozystack installs its own addons such as cert-manager into such a
cluster. The release waits for the cluster's own release
(`dependsOn: kubernetes-<cluster>`) and creates the namespace `amaenetes`
inside the cluster.

The chart that goes into the cluster, `amaenetes-components`, is generated from
`deploy/` by `tools/gen-components.py`: the same manifests that
`kubectl apply -k deploy/overlays/default` installs, with the image, the
scheduler settings and the operator switches turned into values. A template
edited by hand fails `gen-components.py --check`, and `check.py` renders the
chart with everything switched on and compares it with the kustomize output
of `deploy/`, object by object. The CRDs carry `helm.sh/resource-policy: keep`:
removing the application leaves the users' HelmReleases, databases and
certificates in place.

The application exposes what the README describes for a plain installation:

* `scheduler.replicas` and `scheduler.interval`;
* `defaultScheduler`, which replaces kube-scheduler (read the lease handover
  section of the main README first);
* each operator's switch, with its own options: Helm (`clusterWide` or a list
  of `namespaces` to manage), Postgres, ACME (`certManagerCompat`), CronJob
  (`batch` for `batch/v1` CronJobs) and external-dns (`dnsEndpointCRD`,
  `settings`).

The external-dns credentials never travel through the application's values,
which any reader of the tenant can see. The tenant puts them into a Secret of
its own namespace and names it in `operators.externalDNS.credentialsSecret`,
with the keys in `credentialsKeys`. Flux reads each key with `valuesFrom` and
hands it to the chart, which stores it as a Secret inside the tenant cluster.
Switching external-dns on without a Secret is refused when the form is saved.

## How the labs run

The labs compile and run Amae in the browser, without a server. The question
was whether a browser can do what `bin/tc --platform=wasm` does, and it can,
with the same compiler and the same flags:

1. The compiler is `compiler.amae` itself, built for the browser: Emscripten
   4.0.10 compiles its hosted C (`build/tc-core.c`) together with the hosted
   runtime into a WebAssembly module of 1.3 MB (330 KB compressed). For the
   program in front of it, this module writes C identical, byte for byte, to
   what `AMAE_PLATFORM=wasm build/tc-core` writes natively; this was compared
   for every program in `examples/`.
2. Clang 21 and wasm-ld from YoWASP (`@yowasp/clang` 21.1.4-3, which runs in
   any browser) compile that C with the flags `web/tools/build-runtime.mjs`
   reads out of `bin/tc`, and link it with the runtime objects that the same
   Clang compiled when the image was built. The build fails if `bin/tc`
   changes in a way the reader does not recognize.
3. `web/src/host.js` runs the module with the contract of
   `runtime/wasm/imports.h`, as `tests/wasm/common/host.c` does: the start
   event, letters, timers, answers and the world, with real time.

The proof is the golden programs. `node web/test/labs.test.mjs <dist> --golden`
takes every program of `tests/golden` that the wasm platform runs (148 of
them), compiles each through the browser's toolchain and compares what it said,
what it wrote to standard error and its exit code with the recording, for the
first and the second run. All 148 matched: 33 compile errors word for word, and
115 programs in both runs. The same test checks the labs: every starter fails,
every solution passes on runs 0, 1 and 2, and a wrong answer that comes close
to the goal fails. In Chromium (`web/test/browser.py`) a check takes about
half a second once Clang is loaded.

The price is the download. Clang is 73 MB, 22 MB compressed (the whole site
is 101 MB, 27 MB compressed), and the first check waits for it; after that the browser keeps it in its cache. The
compiler's memory of authors and wounds, which makes the second run of a
program differ from the first, is kept in the browser's local storage, as the
native compiler keeps it in `~/.amae`.

The same files are served by the `amae-lab` application (the image
`ghcr.io/tym83/amae/web`) and by GitHub Pages (`.github/workflows/pages.yml`).

## Images

| Image | Built from | Used by |
|---|---|---|
| `ghcr.io/tym83/amae/runtime` | `Dockerfile` | `amaenetes`: the scheduler and the operators |
| `ghcr.io/tym83/amae/web` | `web/Containerfile` | `amae-lab` and `amae-handbook` |

The charts in the tree name them with the tag `dev`. When a release is
published, `tools/pin-images.py --release vX.Y.Z --pin` rewrites every
reference to the release tag and the registry digest, and `check.py` refuses a
catalog whose references carry different tags.

## Checks

```
make check        # python3 tools/check.py
make validate     # cozypkg validate repos/amaenetes
```

`check.py` runs 110 checks. Ten of them are mutations and negative controls: the thing
being checked is broken on purpose (an extra index field, a stale generated
template, a shifted artifact prefix, an unknown operator, an image on another
tag), and the check must fail. A check that cannot fail checks nothing.

The checks need helm, kubectl, flux and cozypkg on `PATH`, with Python's
`yaml` and `jsonschema`. The same checks run in `.github/workflows/publish.yml`
before the artifact is pushed.

`--helm-lint` stays off in `cozypkg validate`: helm treats an icon path like
`/logos/amaenetes.svg` as an error, although that is Cozystack's own
convention.

## Release order

1. The change goes into a branch;
   `gh workflow run publish.yml -R tym83/amae --ref <branch> -f tag=dev`
   builds both images for amd64 and arm64, checks the labs and the golden
   programs, signs the images and pushes the catalog under the tag `dev`.
2. `tools/sandbox-e2e.sh` runs as a tenant on a live Cozystack: it installs
   the applications from the `dev` artifact, waits for the scheduler in the
   tenant cluster, schedules a pod with it, checks the labs and the handbook
   through the service, then removes everything and makes sure nothing is
   left.
3. A green run means merge, tag, and
   `gh workflow run publish.yml -R tym83/amae --ref main -f tag=vX.Y.Z`.

A release always runs from main: the cosign identity is the workflow file and
the ref it ran from, and the meta-index entry names
`publish.yml@refs/heads/main`.
