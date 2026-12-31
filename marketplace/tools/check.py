#!/usr/bin/env python3
"""Checks of the Amaenetes catalog.

The standard Cozystack validator checks the repository structure and the
references in ApplicationDefinition. It does not know what matters for this
catalog, so we check it here:

  * the chart that goes into the tenant cluster says what deploy/ says (it is
    generated from it) and installs the same objects;
  * the amaenetes application targets the tenant cluster, never the tenant
    namespace, and keeps credentials out of its values;
  * artifact references inside the meta-application and inside amaenetes
    (the parent chart renders HelmRelease objects for components of the same
    repository; if a name drifts, nothing is installed and nothing says so);
  * the catalog descriptions built by the generator have not fallen behind the
    chart schemas, and every chart's defaults pass its schema.

Every check that asserts something comes with a mutation: the thing being
checked is broken on purpose, and the check must fail. A check that cannot
fail checks nothing.
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPO = ROOT.parent
COZYPKG = shutil.which("cozypkg") or "/tmp/cozypkg"
REPOS = ["amaenetes"]
APPS = ROOT / "repos/amaenetes/packages/apps"
PKG = ROOT / "repos/amaenetes/packages"
SOURCE = ROOT / "repos/amaenetes/packages/sources/amaenetes.yaml"

ok_count = 0
fail_count = 0


def report(passed: bool, text: str) -> None:
    global ok_count, fail_count
    if passed:
        ok_count += 1
        print(f"  ✅ {text}")
    else:
        fail_count += 1
        print(f"  ❌ {text}")


def run(args: list[str], cwd: pathlib.Path | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(args, cwd=cwd or ROOT, capture_output=True, text=True)


def render(chart: str, *args: str) -> tuple[list[dict], subprocess.CompletedProcess]:
    r = run(["helm", "template", "t", str(APPS / chart), "--namespace", "tenant-x", *args])
    docs = [d for d in yaml.safe_load_all(r.stdout) if isinstance(d, dict)] if r.returncode == 0 else []
    return docs, r


def artifact_name(ps: str, variant: str, component: str) -> str:
    part = lambda s: s.replace(".", "-")
    return f"{part(ps)}-{part(variant)}-{part(component)}"


def declared_artifacts() -> set[str]:
    src = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    return {artifact_name(src["metadata"]["name"], v["name"], c["name"])
            for v in src["spec"]["variants"] for c in v["components"]}


def mutate(path: pathlib.Path, change, probe) -> object:
    """Apply change to the file's text, run probe, restore the file."""
    original = path.read_text(encoding="utf-8")
    try:
        path.write_text(change(original), encoding="utf-8")
        return probe()
    finally:
        path.write_text(original, encoding="utf-8")


# ─── 1. Meta-index ──────────────────────────────────────────────────────────
def check_index() -> None:
    print("\nMeta-index")
    r = run([COZYPKG, "search", "--index", "index"])
    entries = [l for l in r.stdout.splitlines()[1:] if l.strip()]
    files = len(list((ROOT / "index").glob("*.yaml")))
    report(r.returncode == 0 and len(entries) == files, f"cozypkg reads the index, entries: {len(entries)} of {files}")
    victim = ROOT / "index/amaenetes.yaml"
    bad = mutate(victim, lambda t: t + "kind: Scheduler\n", lambda: run([COZYPKG, "search", "--index", "index"]))
    report(bad.returncode != 0 or "unknown field" in (bad.stdout + bad.stderr),
           "mutation: an extra field in an index entry is rejected")
    for f in sorted((ROOT / "index").glob("*.yaml")):
        entry = yaml.safe_load(f.read_text(encoding="utf-8"))
        report(bool(entry.get("tags")), f"entry {entry['name']} has tags")
        report(entry["signing"]["identity"].endswith("/.github/workflows/publish.yml@refs/heads/main"),
               f"entry {entry['name']} is signed by publish.yml on main")


# ─── 2. Standard validator ──────────────────────────────────────────────────
def validate(path: str) -> tuple[bool, str]:
    r = run([COZYPKG, "validate", path])
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else "(empty)"
    errs = re.search(r"(\d+) error", tail)
    return bool(errs) and errs.group(1) == "0", tail


def check_validate() -> None:
    print("\nCozystack validator")
    for repo in REPOS:
        ok, tail = validate(f"repos/{repo}")
        report(ok, f"repos/{repo}: {tail}")
        # Only packages/ goes into the artifact, with the prefix stripped.
        ok, tail = validate(f"repos/{repo}/packages")
        report(ok, f"repos/{repo} in published form: {tail}")
    moved = ROOT / "repos/amaenetes/sources-moved-for-test.yaml"
    try:
        SOURCE.rename(moved)
        bad = run([COZYPKG, "validate", "repos/amaenetes/packages"])
        report("no-packagesource" in bad.stdout, "mutation: a source manifest outside packages/ breaks the published form")
    finally:
        moved.rename(SOURCE)
    victim = ROOT / "repos/amaenetes/packages/system/amaenetes-rd/cozyrds/amae-lab.yaml"
    bad = mutate(victim, lambda t: t.replace("amae-amaenetes-default-amae-lab", "nonsense-does-not-exist"),
                 lambda: run([COZYPKG, "validate", "repos/amaenetes"]))
    report("appdef-dangling" in bad.stdout, "mutation: a broken chart reference is caught by the validator")
    r = run([COZYPKG, "validate", "repos/amaenetes"])
    report("(privileged)" not in r.stdout, "nothing in the repository needs cluster-level trust")


# ─── 3. Catalog descriptions and schemas ────────────────────────────────────
def check_generated() -> None:
    print("\nCatalog application descriptions")
    for rd in sorted(ROOT.glob("repos/*/packages/system/*-rd")):
        before = {p.name: p.read_text(encoding="utf-8") for p in (rd / "cozyrds").glob("*.yaml")}
        r = run([sys.executable, "tools/gen-appdefs.py", str(rd)])
        after = {p.name: p.read_text(encoding="utf-8") for p in (rd / "cozyrds").glob("*.yaml")}
        report(r.returncode == 0 and before == after, f"{rd.relative_to(ROOT)}: generated output matches the tree")
        spec = yaml.safe_load((rd / "appdefs.yaml").read_text(encoding="utf-8"))
        packages = rd.parents[1]
        for app in spec["apps"]:
            doc = yaml.safe_load((rd / "cozyrds" / f"{app['component']}.yaml").read_text(encoding="utf-8"))
            in_catalog = json.loads(doc["spec"]["application"]["openAPISchema"])
            in_chart = json.loads((packages / app["chartPath"] / "values.schema.json").read_text(encoding="utf-8"))
            report(in_catalog == in_chart, f"{app['component']}: catalog schema matches the chart schema")
            # ApplicationDefinition is cluster-scoped: names and kinds carry the
            # project's prefix, so they cannot collide with another catalog's.
            report(doc["metadata"]["name"].startswith("amae") and doc["spec"]["application"]["kind"].startswith("Amae"),
                   f"{app['component']}: name and kind carry the prefix ({doc['spec']['application']['kind']})")
            report(doc["spec"]["application"]["plural"] != doc["spec"]["application"]["singular"],
                   f"{app['component']}: plural differs from singular")


def check_components_declared_twice() -> None:
    """An application declared only in the catalog has nothing to deploy from."""
    print("\nEvery catalog application is a component of the source")
    declared = {c["name"] for v in yaml.safe_load(SOURCE.read_text(encoding="utf-8"))["spec"]["variants"]
                for c in v["components"]}
    spec = yaml.safe_load((ROOT / "repos/amaenetes/packages/system/amaenetes-rd/appdefs.yaml").read_text(encoding="utf-8"))
    for app in spec["apps"]:
        report(app["component"] in declared, f"{app['component']} is declared both in the catalog and in the source")
    shown = {a["component"] for a in spec["apps"]}
    report("amaenetes-components" in declared and "amaenetes-components" not in shown,
           "amaenetes-components is published but not shown in the catalog")


def schema_errors(schema: dict, doc: object) -> list[str]:
    import jsonschema
    return [e.message for e in jsonschema.Draft7Validator(schema).iter_errors(doc)]


def check_schemas() -> None:
    print("\nValues schemas")
    charts = sorted(p.parent for p in APPS.glob("*/values.schema.json"))
    for chart in charts:
        schema = json.loads((chart / "values.schema.json").read_text(encoding="utf-8"))
        values = yaml.safe_load((chart / "values.yaml").read_text(encoding="utf-8")) or {}
        errs = schema_errors(schema, values)
        report(not errs, f"{chart.name}: the defaults pass the schema" + (f": {errs[:2]}" if errs else ""))
        # cozystack-engine adds _cluster and _namespace to every tenant
        # application's values; a closed root makes Helm reject them all.
        report(schema.get("additionalProperties") is not False, f"{chart.name}: the schema root is open for engine keys")
        engine = dict(values, _cluster={"x": 1}, _namespace={"y": 2})
        report(not schema_errors(schema, engine), f"{chart.name}: values with the engine's keys pass")
        documented = {k for k in values}
        report(documented <= set(schema.get("properties", {})), f"{chart.name}: every value has a schema")
    # Mutation: the components schema refuses an unknown operator.
    bad = schema_errors(json.loads((APPS / "amaenetes-components/values.schema.json").read_text(encoding="utf-8")),
                        {"operators": {"helm": {"enabled": True, "clusterWide": False, "namespaces": []},
                                       "postgres": {"enabled": True}, "acme": {"enabled": True, "certManagerCompat": False},
                                       "cronjob": {"enabled": True, "batch": False, "batchNamespaces": ""},
                                       "externalDNS": {"enabled": False, "dnsEndpointCRD": False, "settings": {}, "credentials": {}},
                                       "kafka": {"enabled": True}}})
    report(bool(bad), "mutation: an operator the chart does not have is refused by the schema")
    # A string a tenant orders is rendered into YAML that helm-controller applies
    # with its own rights: a value with a newline and "---" would add an object.
    # Every string the templates do not escape themselves needs a pattern.
    free_text = {"amae-handbook": {".title", ".pages[].title", ".pages[].body"},
                 "amaenetes-components": {".operators.externalDNS.credentials.*"}}
    def open_strings(s: dict, path: str = "") -> list[str]:
        out = []
        if s.get("type") == "string" and not ({"pattern", "enum"} & set(s)):
            out.append(path)
        for k, v in (s.get("properties") or {}).items():
            out += open_strings(v, f"{path}.{k}")
        if isinstance(s.get("items"), dict):
            out += open_strings(s["items"], f"{path}[]")
        if isinstance(s.get("additionalProperties"), dict):
            out += open_strings(s["additionalProperties"], f"{path}.*")
        return out
    for chart in charts:
        schema = json.loads((chart / "values.schema.json").read_text(encoding="utf-8"))
        loose = sorted(set(open_strings(schema)) - free_text.get(chart.name, set()))
        report(not loose, f"{chart.name}: every string value has a pattern" + (f": {loose}" if loose else ""))
    inj = "x\n---\napiVersion: v1\nkind: ConfigMap\nmetadata: {name: injected}"
    am = json.loads((APPS / "amaenetes/values.schema.json").read_text(encoding="utf-8"))
    report(bool(schema_errors(am, {"kubeconfigSecret": inj})) and bool(schema_errors(am, {"artifactPrefix": inj})),
           "mutation: a value that would add an object to the release is refused by the schema")


# ─── 4. The chart for the tenant cluster says what deploy/ says ─────────────
def objects(docs: list[dict]) -> set[tuple[str, str, str]]:
    return {(d["kind"], (d.get("metadata") or {}).get("namespace", ""), d["metadata"]["name"]) for d in docs}


ALL_ON = ["--set", "defaultScheduler=true", "--set", "operators.cronjob.batch=true",
          "--set", "operators.helm.clusterWide=true", "--set", "operators.acme.certManagerCompat=true",
          "--set", "operators.externalDNS.enabled=true", "--set", "operators.externalDNS.dnsEndpointCRD=true",
          "--set", "operators.externalDNS.credentials.PDNS_API_KEY=k"]


def kustomize_everything() -> list[dict]:
    """What deploy/ installs with every part and component, without the Namespace."""
    with tempfile.TemporaryDirectory(dir=REPO / "build" if (REPO / "build").is_dir() else REPO) as t:
        work = pathlib.Path(t)
        up = "../" * len(work.relative_to(REPO).parts)
        k = {"apiVersion": "kustomize.config.k8s.io/v1beta1", "kind": "Kustomization",
             "resources": [f"{up}deploy/base", f"{up}deploy/default-scheduler", f"{up}deploy/crds/dnsendpoint.yaml"],
             "components": [f"{up}deploy/components/{c}" for c in ("cronjob-batch", "helm-cluster", "cert-manager-compat")]}
        (work / "kustomization.yaml").write_text(yaml.safe_dump(k), encoding="utf-8")
        r = run(["kubectl", "kustomize", "--load-restrictor", "LoadRestrictionsNone", str(work)])
        if r.returncode:
            print(r.stderr)
            return []
        return [d for d in yaml.safe_load_all(r.stdout) if isinstance(d, dict) and d["kind"] != "Namespace"]


def check_components() -> None:
    print("\nThe chart for the tenant cluster (amaenetes-components)")
    r = run([sys.executable, "tools/gen-components.py", "--check"])
    report(r.returncode == 0, "the generated templates match deploy/" + ("" if r.returncode == 0 else f": {r.stdout.strip()}"))
    victim = APPS / "amaenetes-components/templates/gen-scheduler.yaml"
    bad = mutate(victim, lambda t: t.replace("AMAENETES_INTERVAL", "AMAENETES_INTERVAL_X"),
                 lambda: run([sys.executable, "tools/gen-components.py", "--check"]))
    report(bad.returncode != 0, "mutation: a template edited by hand is caught as stale")

    want = kustomize_everything()
    docs, r = render("amaenetes-components", *ALL_ON)
    report(r.returncode == 0, "everything switched on renders" + ("" if r.returncode == 0 else f": {r.stderr.strip()}"))
    # deploy/ leaves the external-dns Secret to the user; the chart makes it
    # from the Secret the user names.
    missing = objects(want) - objects(docs)
    extra = objects(docs) - objects(want) - {("Secret", "amaenetes", "amaenetes-external-dns")}
    report(bool(want) and not missing, f"it installs every object deploy/ installs ({len(objects(want))})"
           + (f"; missing {sorted(missing)[:3]}" if missing else ""))
    report(not extra, "and nothing deploy/ does not" + (f": {sorted(extra)[:3]}" if extra else ""))
    # The same objects field by field, apart from the values the chart sets.
    kustom = {(d["kind"], d["metadata"].get("namespace", ""), d["metadata"]["name"]): d for d in want}
    differ = []
    for d in docs:
        key = (d["kind"], d["metadata"].get("namespace", ""), d["metadata"]["name"])
        if key not in kustom or d["kind"] in ("Deployment", "Secret", "CustomResourceDefinition"):
            continue
        if d != kustom[key]:
            differ.append(key)
    report(not differ, "RBAC, ConfigMaps and service accounts are deploy/'s own" + (f": {differ[:3]}" if differ else ""))

    images = {c["image"] for d in docs for c in ((d.get("spec") or {}).get("template") or {}).get("spec", {}).get("containers", [])}
    # The repository, not the tag: publish.yml pins the tag and digest before
    # these checks run, and check_images keeps the tags consistent.
    report({repo_of(i) for i in images} == {"ghcr.io/tym83/amae/runtime"}, f"every container runs the image from the values: {sorted(images)}")
    report(not [d for d in docs if d["kind"] == "Namespace"], "no Namespace object: the HelmRelease creates amaenetes")
    crds = [d for d in docs if d["kind"] == "CustomResourceDefinition"]
    kept = [d for d in crds if (d["metadata"].get("annotations") or {}).get("helm.sh/resource-policy") == "keep"]
    report(crds and len(kept) == len(crds), f"removing the application keeps the CRDs and the users' objects ({len(kept)} of {len(crds)})")

    base, r = render("amaenetes-components")
    deployments = {d["metadata"]["name"] for d in base if d["kind"] == "Deployment"}
    report(deployments == {"scheduler", "parting", "counsel", "amaenetes-mediator", "amaenetes-helm",
                           "amaenetes-postgres", "amaenetes-acme", "amaenetes-cronjob"},
           f"by default: the scheduler, its three helpers and four operators ({len(deployments)})")
    for op, dep in [("helm", "amaenetes-helm"), ("postgres", "amaenetes-postgres"),
                    ("acme", "amaenetes-acme"), ("cronjob", "amaenetes-cronjob")]:
        off, _ = render("amaenetes-components", "--set", f"operators.{op}.enabled=false")
        names = {d["metadata"]["name"] for d in off if d["kind"] == "Deployment"}
        crd_groups = {d["spec"]["group"] for d in off if d["kind"] == "CustomResourceDefinition"}
        report(dep not in names and names == deployments - {dep}, f"{op} switches off on its own")
        if op != "cronjob":
            report(f"{op}.amae.io" not in crd_groups, f"{op} off leaves out its CRDs")
    _, r = render("amaenetes-components", "--set", "operators.externalDNS.enabled=true")
    report(r.returncode != 0 and "credentials" in r.stderr, "external-dns without credentials is refused")

    docs, _ = render("amaenetes-components", "--set", "scheduler.replicas=3", "--set", "scheduler.interval=7",
                     "--set", "operators.helm.namespaces={shop,blog}")
    sched = next(d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"] == "scheduler")
    env = {e["name"]: e.get("value") for e in sched["spec"]["template"]["spec"]["containers"][0]["env"]}
    report(sched["spec"]["replicas"] == 3 and env.get("AMAENETES_INTERVAL") == "7", "the scheduler takes replicas and interval")
    targets = {d["metadata"]["namespace"] for d in docs if d["kind"] == "RoleBinding" and d["metadata"]["name"] == "amaenetes-helm"}
    report(targets == {"shop", "blog"}, f"the Helm controller is granted exactly the namespaces named: {sorted(targets)}")

    docs, _ = render("amaenetes-components", "--set", "operators.cronjob.batch=true",
                     "--set", "operators.externalDNS.enabled=true",
                     "--set", "operators.externalDNS.settings.EXTERNAL_DNS_POLICY=upsert-only",
                     "--set", "operators.externalDNS.credentials.CF_API_TOKEN=t")
    cron = next(d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"] == "amaenetes-cronjob")
    env = {e["name"]: e.get("value") for e in cron["spec"]["template"]["spec"]["containers"][0]["env"]}
    report(env.get("CRONJOB_BATCH") == "1" and env.get("CRONJOB_BATCH_NAMESPACES") == "amae.io/cronjob=amae",
           "batch/v1 CronJobs switch on as deploy/components/cronjob-batch does")
    dns = next(d for d in docs if d["kind"] == "Deployment" and d["metadata"]["name"] == "amaenetes-external-dns")
    c = dns["spec"]["template"]["spec"]["containers"][0]
    env = {e["name"]: e.get("value") for e in c["env"]}
    secret = next(d for d in docs if d["kind"] == "Secret")
    report(env.get("EXTERNAL_DNS_POLICY") == "upsert-only" and "PDNS_API_KEY" not in env
           and c.get("envFrom") == [{"secretRef": {"name": "amaenetes-external-dns"}}]
           and secret["stringData"] == {"CF_API_TOKEN": "t"},
           "external-dns takes its settings from values and its credentials from a Secret")
    # The settings the application offers by default are deploy/'s own.
    base_env = {e["name"]: e.get("value") for d in want if d["kind"] == "Deployment" and d["metadata"]["name"] == "amaenetes-external-dns"
                for e in d["spec"]["template"]["spec"]["containers"][0]["env"] if "value" in e}
    defaults = yaml.safe_load((APPS / "amaenetes/values.yaml").read_text(encoding="utf-8"))["operators"]["externalDNS"]["settings"]
    report(defaults == {k: v for k, v in base_env.items() if k not in ("KUBECONFIG", "KUBE_CONTEXT", "HOME")},
           "the default external-dns settings are deploy/'s")


# ─── 5. The amaenetes application ───────────────────────────────────────────
def targets_tenant_cluster(hr: dict) -> bool:
    ref = ((hr.get("spec") or {}).get("kubeConfig") or {}).get("secretRef") or {}
    return bool(ref.get("name")) and bool(ref.get("key"))


def check_amaenetes() -> None:
    print("\nThe amaenetes application")
    declared = declared_artifacts()
    docs, r = render("amaenetes", "--set", "cluster=stand")
    hr = [d for d in docs if d["kind"] == "HelmRelease"]
    report(len(docs) == 1 and len(hr) == 1, f"it renders one HelmRelease and nothing else ({len(docs)} objects)")
    if not hr:
        return
    spec = hr[0]["spec"]
    report(spec["kubeConfig"]["secretRef"] == {"name": "kubernetes-stand-admin-kubeconfig", "key": "super-admin.svc"},
           "the release targets the tenant cluster through its admin kubeconfig")
    report(spec["chartRef"]["name"] in declared, f"its chart is a component of this repository: {spec['chartRef']['name']}")
    report(spec["dependsOn"] == [{"name": "kubernetes-stand", "namespace": "tenant-x"}], "it waits for the cluster's own release")
    report(spec["targetNamespace"] == "amaenetes" and spec["install"]["createNamespace"] is True,
           "it installs into namespace amaenetes and creates it")

    comp_schema = json.loads((APPS / "amaenetes-components/values.schema.json").read_text(encoding="utf-8"))
    errs = schema_errors(comp_schema, spec["values"])
    report(not errs, "the values it passes are accepted by the components' schema" + (f": {errs[:2]}" if errs else ""))

    broken, _ = render("amaenetes", "--set", "cluster=stand", "--set", "artifactPrefix=wrong-prefix")
    ref = next(d for d in broken if d["kind"] == "HelmRelease")["spec"]["chartRef"]["name"]
    report(ref not in declared, "mutation: a shifted prefix leaves the reference dangling")
    _, r = render("amaenetes")
    report(r.returncode != 0 and "cluster" in r.stderr, "without a cluster it is refused")
    docs, _ = render("amaenetes", "--set", "cluster=stand", "--set", "kubeconfigSecret=mine")
    spec2 = docs[0]["spec"]
    report(spec2["kubeConfig"]["secretRef"]["name"] == "mine" and "dependsOn" not in spec2,
           "a kubeconfig of the user's own replaces the cluster's")

    _, r = render("amaenetes", "--set", "cluster=stand", "--set", "operators.externalDNS.enabled=true")
    report(r.returncode != 0 and "credentialsSecret" in r.stderr, "external-dns without a Secret is refused")
    docs, _ = render("amaenetes", "--set", "cluster=stand", "--set", "operators.externalDNS.enabled=true",
                     "--set", "operators.externalDNS.credentialsSecret=pdns",
                     "--set", "operators.externalDNS.credentialsKeys={PDNS_API_KEY,PDNS_API_URL}")
    spec3 = docs[0]["spec"]
    report(spec3["valuesFrom"] == [
        {"kind": "Secret", "name": "pdns", "valuesKey": "PDNS_API_KEY", "targetPath": "operators.externalDNS.credentials.PDNS_API_KEY"},
        {"kind": "Secret", "name": "pdns", "valuesKey": "PDNS_API_URL", "targetPath": "operators.externalDNS.credentials.PDNS_API_URL"}]
           and "credentials" not in spec3["values"]["operators"]["externalDNS"],
           "credentials travel from the user's Secret by valuesFrom, never through values")
    # Negative control: a release without kubeConfig would install the
    # scheduler, with its cluster-wide roles, into the management cluster.
    report(targets_tenant_cluster(hr[0]) and not targets_tenant_cluster({"spec": {"releaseName": "amaenetes"}}),
           "negative control: a release that would land in the management cluster is recognized")


# ─── 6. The meta-application ────────────────────────────────────────────────
def workbench_refs(*args: str) -> set[str]:
    docs, _ = render("amae-workbench", *args)
    return {d["spec"]["chartRef"]["name"] for d in docs if d["kind"] == "HelmRelease"}


def check_workbench() -> None:
    print("\nThe meta-application (amae-workbench)")
    declared = declared_artifacts()
    refs = workbench_refs("--set", "cluster=stand")
    report(len(refs) == 3, f"it orders {len(refs)} parts")
    report(refs and refs <= declared, "all its references lead to components of this same repository")
    broken = workbench_refs("--set", "cluster=stand", "--set", "artifactPrefix=wrong-prefix")
    report(broken and not (broken <= declared), "mutation: a shifted prefix leaves the references dangling")
    _, r = render("amae-workbench", "--set", "amaenetes=false", "--set", "lab=false", "--set", "handbook=false")
    report(r.returncode != 0, "an empty environment is refused")
    _, r = render("amae-workbench")
    report(r.returncode != 0 and "cluster" in r.stderr, "Amaenetes without a cluster is refused")
    report(len(workbench_refs("--set", "amaenetes=false")) == 2, "the labs and the handbook alone need no cluster")
    docs, r = render("amae-workbench", "--set", "cluster=stand", "--set-json", 'amaenetesValues={"scheduler":{"replicas":1,"interval":9}}')
    part = next(d for d in docs if d["kind"] == "HelmRelease" and d["metadata"]["name"].endswith("-amaenetes"))
    report(part["spec"]["values"]["cluster"] == "stand" and part["spec"]["values"]["scheduler"]["interval"] == 9,
           "the amaenetes part gets the cluster and the further values")


# ─── 7. Labs and handbook ───────────────────────────────────────────────────
def repo_of(ref: str) -> str:
    """ghcr.io/x/y:tag@sha256:... -> ghcr.io/x/y"""
    ref = ref.split("@", 1)[0]
    head, _, tail = ref.rpartition(":")
    return head if head and "/" not in tail else ref


def check_web() -> None:
    print("\nLabs and handbook")
    docs, _ = render("amae-lab")
    dep = next(d for d in docs if d["kind"] == "Deployment")
    c = dep["spec"]["template"]["spec"]["containers"][0]
    report(c["readinessProbe"]["httpGet"]["path"] == "/lab.html", "the labs are ready when lab.html is served")
    report(c["securityContext"].get("readOnlyRootFilesystem") is True, "the labs' root file system is read-only")
    docs, _ = render("amae-lab", "--set", "host=lab.example.org")
    report(any(d["kind"] == "Ingress" for d in docs), "a host name gives the labs an ingress")
    docs, _ = render("amae-handbook")
    dep = next(d for d in docs if d["kind"] == "Deployment")
    report(repo_of(dep["spec"]["template"]["spec"]["containers"][0]["image"]) == "ghcr.io/tym83/amae/web",
           "the handbook is the web image by default")
    pages = json.dumps([{"name": "p1", "title": "Chapter <1>", "body": "a\nb <tag> &"}])
    docs, _ = render("amae-handbook", "--set", "image=", "--set-json", f"pages={pages}")
    cm = next((d for d in docs if d["kind"] == "ConfigMap" and d["metadata"]["name"].endswith("-pages")), None)
    report(cm is not None and "&lt;tag&gt;" in cm["data"]["p1.html"], "pages from the values are served escaped")
    _, r = render("amae-handbook", "--set", "image=")
    report(r.returncode != 0, "mutation: a handbook without a source is refused")
    # nginx starts a worker per core of the NODE with worker_processes auto.
    conf = (REPO / "web/nginx.conf").read_text(encoding="utf-8")
    report("worker_processes 1;" in conf and "gzip_static on;" in conf, "the web image pins one nginx worker and serves gzip copies")
    cf = (REPO / "web/Containerfile").read_text(encoding="utf-8")
    report("COPY web/nginx.conf /etc/nginx/nginx.conf" in cf, "the web image carries that configuration")
    for need in ("index.html", "lab.html", "tc/tc-core.wasm", "clang/llvm.core.wasm", "toolchain.json"):
        report(need in cf, f"the web image build checks it has {need}")


def check_images() -> None:
    print("\nImages")
    r = run([sys.executable, "tools/pin-images.py", "--check"])
    report(r.returncode == 0, "every image reference carries one tag" + ("" if r.returncode == 0 else f": {r.stdout.strip()}"))
    victim = APPS / "amae-lab/values.yaml"
    bad = mutate(victim, lambda t: re.sub(r"web:[A-Za-z0-9_][A-Za-z0-9_.-]*(@sha256:[a-f0-9]{64})?", "web:v9.9.9", t, count=1),
                 lambda: run([sys.executable, "tools/pin-images.py", "--check"]))
    report(bad.returncode != 0, "mutation: an image left on another tag is caught")
    with tempfile.TemporaryDirectory() as t:
        copy = pathlib.Path(t) / "marketplace"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("__pycache__"))
        r = run([sys.executable, str(copy / "tools/pin-images.py"), "--release", "v1.2.3"], cwd=copy)
        text = "".join(p.read_text(encoding="utf-8") for p in (copy / "repos").rglob("*.yaml"))
        report(r.returncode == 0 and ":dev" not in text and "tag: dev" not in text and "web:v1.2.3" in text and "tag: v1.2.3" in text,
               "a release rewrites every reference to its tag")


def check_artifact_contents() -> None:
    """Everything the charts see reaches the cluster."""
    print("\nCatalog artifact contents")
    if not shutil.which("flux"):
        report(False, "flux not found; nothing to build the artifact with")
        return
    links = [p for p in (ROOT / "repos").rglob("*") if p.is_symlink()]
    report(not links, "the repository has no symlinks, which flux would leave out")
    for repo in REPOS:
        src = ROOT / "repos" / repo
        want = {str(p.relative_to(src)) for p in (src / "packages").rglob("*") if p.is_file()}
        with tempfile.TemporaryDirectory() as t:
            art = pathlib.Path(t) / "a.tgz"
            r = run(["flux", "build", "artifact", "--path", str(src), "--output", str(art)])
            have = set()
            if r.returncode == 0:
                with tarfile.open(art) as tf:
                    have = {m.name for m in tf.getmembers() if m.isfile()}
        lost = sorted(want - have)
        report(r.returncode == 0 and not lost, f"{repo}: the artifact has all {len(want)} files of the tree"
               + (f"; missing: {', '.join(lost[:5])}" if lost else ""))


def check_wait_strategy() -> None:
    """An application that renders HelmReleases must not wait for them (poller holds a helm-controller worker)."""
    print("\nWait strategy")
    def renders_releases(component):
        return any("kind: HelmRelease" in t.read_text(encoding="utf-8")
                   for t in (PKG / "apps" / component / "templates").glob("*"))
    def waiting(docs):
        return [d["metadata"]["name"] for d in docs
                if renders_releases(d["metadata"]["name"]) and d["spec"]["release"].get("waitStrategy") != "legacy"]
    docs = [yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(PKG.glob("system/*-rd/cozyrds/*.yaml"))]
    parents = [d["metadata"]["name"] for d in docs if renders_releases(d["metadata"]["name"])]
    report(bool(parents) and not waiting(docs), f"applications that render HelmReleases use waitStrategy legacy: {parents}")
    probe = json.loads(json.dumps(next(d for d in docs if d["metadata"]["name"] in parents)))
    probe["spec"]["release"].pop("waitStrategy", None)
    report(waiting([probe]) == [probe["metadata"]["name"]], "negative control: a parent without waitStrategy is recognized")


# Tenant releases go to the tenant helm-controller: the shared flux of
# cozy-fluxcd runs in the host network and cannot resolve the *.svc address in
# a tenant cluster's kubeconfig. Cozystack marks its own tenant releases so.
# Where flux-shard-operator runs, its admission webhook rewrites the key to the
# tenant's shard (checked live: `tenants` became `shard0`); without it the key
# sends the release to the tenant helm-controller.
TENANT_RENDERS = [("amaenetes", ("--set", "cluster=x")),
                  ("amae-workbench", ("--set", "cluster=x", "--set", "amaenetes=true", "--set", "lab=true", "--set", "handbook=true"))]


def unsharded(chart: str, args) -> list[str]:
    docs, r = render(chart, *args)
    if r.returncode != 0:
        return [f"{chart}: render failed: {r.stderr.strip()[:200]}"]
    releases = [d for d in docs if d.get("kind") == "HelmRelease"]
    if not releases:
        return [f"{chart}: renders no HelmRelease"]
    return [f"{chart}/{d['metadata']['name']}" for d in releases
            if (d["metadata"].get("labels") or {}).get("sharding.fluxcd.io/key") != "tenants"]


def check_tenant_shard() -> None:
    print("\nTenant releases")
    for chart, args in TENANT_RENDERS:
        bad = unsharded(chart, args)
        report(not bad, f"every HelmRelease of {chart} carries sharding.fluxcd.io/key: tenants" + (f": {bad}" if bad else ""))
    victim = APPS / "amaenetes/templates/release.yaml"
    bad = mutate(victim, lambda t: t.replace("    sharding.fluxcd.io/key: tenants\n", "", 1),
                 lambda: unsharded(*TENANT_RENDERS[0]))
    report(bool(bad), "mutation: a tenant HelmRelease without the shard key is caught")


def main() -> None:
    print("Checks of the Amaenetes catalog")
    check_index()
    check_validate()
    check_generated()
    check_wait_strategy()
    check_tenant_shard()
    check_components_declared_twice()
    check_schemas()
    check_components()
    check_amaenetes()
    check_workbench()
    check_web()
    check_images()
    check_artifact_contents()
    print(f"\nTotal: passed {ok_count}, failed {fail_count}")
    sys.exit(1 if fail_count else 0)


if __name__ == "__main__":
    main()
