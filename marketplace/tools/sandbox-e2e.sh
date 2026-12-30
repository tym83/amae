#!/bin/sh
# The catalog on a live Cozystack, in one run as a tenant.
#
#   tools/sandbox-e2e.sh            install, check, remove, check nothing is left
#   KEEP=1 tools/sandbox-e2e.sh     leave the applications installed
#
# What it needs (all of it from the environment, nothing is guessed):
#
#   MGMT_KUBECONFIG, MGMT_CONTEXT   the management cluster, as the tenant
#   TENANT                          the tenant namespace, e.g. tenant-tainted
#   CLUSTER                         a Kubernetes application of that tenant
#   TAG                             the catalog tag to test (default dev)
#   MODE                            how the applications are installed:
#     catalog  the catalog is tapped: the applications are created as
#              Amaenetes, AmaeLab and AmaeHandbook objects, as the dashboard
#              form would create them.
#     helm     no tap yet: the charts of the published artifact are installed
#              with helm, amaenetes-components through the cluster's admin
#              kubeconfig, the labs and the handbook into the tenant namespace.
#              This is what the catalog's HelmReleases do, without the
#              ExternalArtifact objects only a tap creates.
#
# The tenant cluster must not run Amaenetes installed some other way (kubectl
# apply -k deploy/...): the scheduler, its CRDs and ClusterRoles exist once per
# cluster. The scenario refuses to start if it finds them.
set -eu

: "${MGMT_KUBECONFIG:?the management cluster kubeconfig}"
: "${MGMT_CONTEXT:?its context}"
: "${TENANT:?the tenant namespace}"
: "${CLUSTER:?the tenant Kubernetes application}"
TAG=${TAG:-dev}
MODE=${MODE:-helm}
REL=${REL:-amae-e2e}
ARTIFACT=oci://ghcr.io/tym83/amae/amaenetes:$TAG
LABEL=amae.io/e2e=catalog

say()  { printf '── %s\n' "$*"; }
ok()   { printf '  ✅ %s\n' "$*"; }
fail() { printf '  ❌ %s\n' "$*"; exit 1; }
mk()   { kubectl --kubeconfig "$MGMT_KUBECONFIG" --context "$MGMT_CONTEXT" "$@"; }

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

say "the tenant cluster $CLUSTER"
mk -n "$TENANT" get secret "kubernetes-$CLUSTER-admin-kubeconfig" -o jsonpath='{.data.super-admin\.conf}' \
  | base64 -d > "$work/cluster.kubeconfig"
tctx=$(kubectl --kubeconfig "$work/cluster.kubeconfig" config current-context)
tk() { kubectl --kubeconfig "$work/cluster.kubeconfig" --context "$tctx" "$@"; }
tk get nodes -o name | grep -q . && ok "reachable, $(tk get nodes -o name | wc -l) node(s)"
if tk get crd relationships.amae.io >/dev/null 2>&1 && ! tk get crd relationships.amae.io -o jsonpath='{.metadata.annotations.meta\.helm\.sh/release-name}' | grep -q .; then
  fail "Amaenetes is already installed in $CLUSTER without Helm; use a cluster of its own"
fi

say "the published artifact $ARTIFACT"
flux pull artifact "$ARTIFACT" --output "$work/catalog" >/dev/null
charts=$work/catalog/packages/apps
for c in amaenetes amaenetes-components amae-lab amae-handbook amae-workbench; do
  test -f "$charts/$c/Chart.yaml" || fail "the artifact has no $c"
done
ok "five charts in the artifact"
grep -q "tag: $TAG" "$charts/amaenetes/values.yaml" && grep -q "web:$TAG" "$charts/amae-lab/values.yaml" \
  && ok "its images are pinned to $TAG"

say "install ($MODE)"
case $MODE in
helm)
  helm --kubeconfig "$work/cluster.kubeconfig" --kube-context "$tctx" upgrade --install amaenetes \
    "$charts/amaenetes-components" -n amaenetes --create-namespace --wait --timeout 10m \
    --set operators.helm.namespaces='{amae-e2e}' --set scheduler.interval=2 >/dev/null
  for c in amae-lab amae-handbook; do
    helm --kubeconfig "$MGMT_KUBECONFIG" --kube-context "$MGMT_CONTEXT" upgrade --install "$c-$REL" \
      "$charts/$c" -n "$TENANT" --wait --timeout 10m --labels "amae.io/e2e=catalog" >/dev/null
  done
  ;;
catalog)
  cat <<EOF | mk -n "$TENANT" apply -f - >/dev/null
apiVersion: apps.cozystack.io/v1alpha1
kind: Amaenetes
metadata: { name: $REL, labels: { amae.io/e2e: catalog } }
spec: { cluster: $CLUSTER, operators: { helm: { enabled: true, clusterWide: false, namespaces: [amae-e2e] } } }
---
apiVersion: apps.cozystack.io/v1alpha1
kind: AmaeLab
metadata: { name: $REL, labels: { amae.io/e2e: catalog } }
spec: {}
---
apiVersion: apps.cozystack.io/v1alpha1
kind: AmaeHandbook
metadata: { name: $REL, labels: { amae.io/e2e: catalog } }
spec: {}
EOF
  for hr in "amaenetes-$REL" "amaenetes-$REL-cluster" "amae-lab-$REL" "amae-handbook-$REL"; do
    mk -n "$TENANT" wait --for=condition=Ready "helmrelease/$hr" --timeout=15m >/dev/null \
      || fail "HelmRelease $hr is not ready"
    ok "HelmRelease $hr is ready"
  done
  ;;
*) fail "MODE=$MODE: helm or catalog" ;;
esac

say "Amaenetes in the tenant cluster"
for d in scheduler parting counsel amaenetes-mediator amaenetes-helm amaenetes-postgres amaenetes-acme amaenetes-cronjob; do
  tk -n amaenetes rollout status "deployment/$d" --timeout=5m >/dev/null || fail "$d is not running"
done
ok "the scheduler, its three helpers and four operators are running"
tk get crd -o name | grep -c 'amae.io' | xargs -I{} echo "  ✅ {} CRDs of amae.io"
tk create namespace amae-e2e >/dev/null 2>&1 || true
tk label namespace amae-e2e "$LABEL" --overwrite >/dev/null
cat <<'EOF' | tk -n amae-e2e apply -f - >/dev/null
apiVersion: v1
kind: Pod
metadata: { name: by-amaenetes, labels: { amae.io/e2e: catalog } }
spec:
  schedulerName: amaenetes
  containers: [{ name: c, image: registry.k8s.io/pause:3.10, resources: { requests: { cpu: 10m, memory: 16Mi } } }]
EOF
tk -n amae-e2e wait --for=condition=PodScheduled pod/by-amaenetes --timeout=3m >/dev/null \
  || fail "the pod with schedulerName amaenetes was not scheduled"
node=$(tk -n amae-e2e get pod by-amaenetes -o jsonpath='{.spec.nodeName}')
ok "Amaenetes scheduled a pod onto $node"

say "the labs and the handbook"
check_page() {  # service, path, text
  out=$(mk -n "$TENANT" run "amae-e2e-curl-$$" --rm -i --restart=Never --quiet --labels="$LABEL" \
    --image=curlimages/curl:8.11.1 -- curl -fsS "http://$1$2" 2>/dev/null) || fail "$1$2 does not answer"
  printf '%s' "$out" | grep -q "$3" || fail "$1$2 does not show \"$3\""
  ok "$1$2 shows \"$3\""
}
lab=$(mk -n "$TENANT" get svc -l app.kubernetes.io/name=amae-lab -o jsonpath='{.items[0].metadata.name}')
book=$(mk -n "$TENANT" get svc -l app.kubernetes.io/name=amae-handbook -o jsonpath='{.items[0].metadata.name}')
check_page "$lab" /lab.html 'Labs in the browser'
check_page "$lab" /toolchain.json '"clang"'
check_page "$book" /tutorial.html 'Learning Amae'
if [ -n "${BROWSER_CHECK:-}" ]; then
  # The labs in Chromium through a port-forward: web/test/browser.py.
  mk -n "$TENANT" port-forward "svc/$lab" 18080:80 >/dev/null 2>&1 &
  pf=$!
  sleep 3
  python3 "$(dirname "$0")/../../web/test/browser.py" http://127.0.0.1:18080/ || { kill $pf; fail "the labs fail in the browser"; }
  kill $pf
fi

[ -n "${KEEP:-}" ] && { say "KEEP=1: left installed"; exit 0; }

say "remove"
tk delete namespace amae-e2e --wait=true >/dev/null
case $MODE in
helm)
  helm --kubeconfig "$work/cluster.kubeconfig" --kube-context "$tctx" uninstall amaenetes -n amaenetes --wait >/dev/null
  tk delete namespace amaenetes --wait=true >/dev/null
  for c in amae-lab amae-handbook; do
    helm --kubeconfig "$MGMT_KUBECONFIG" --kube-context "$MGMT_CONTEXT" uninstall "$c-$REL" -n "$TENANT" --wait >/dev/null
  done
  ;;
catalog)
  mk -n "$TENANT" delete amaeneteses,amaelabs,amaehandbooks -l "$LABEL" --wait=true >/dev/null
  for i in $(seq 60); do
    mk -n "$TENANT" get helmrelease -o name | grep -q "$REL" || break
    sleep 5
  done
  ;;
esac
left=$(mk -n "$TENANT" get all,helmrelease -o name -l "app.kubernetes.io/instance in (amae-lab-$REL,amae-handbook-$REL)" 2>/dev/null | wc -l)
[ "$left" -eq 0 ] && ok "nothing is left in $TENANT" || fail "$left objects left in $TENANT"
tk get ns amaenetes >/dev/null 2>&1 && fail "namespace amaenetes is left in $CLUSTER" || ok "nothing is left in $CLUSTER but the kept CRDs"
tk get crd relationships.amae.io >/dev/null 2>&1 && ok "the CRDs are kept, as helm.sh/resource-policy: keep says"
say "done"
