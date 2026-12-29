# CronJob: questions where the request and the stand disagree

## Where to run the upstream "[sig-apps] CronJob" e2e specs

The stand's kube-controller-manager runs the built-in CronJob controller
(`--controllers=*,bootstrapsigner,tokencleaner`), and the management cluster
is read-only for this task, so the flag cannot be changed there. With both
controllers acting, the e2e specs would test whichever wins each race.

- [chosen] Run the specs in a vcluster 0.38.1 (Kubernetes v1.35.6) in a
  cron-e2e-* namespace of the stand, whose kube-controller-manager starts with
  `--controllers=*,-cronjob-controller`, with the Amae controller in batch/v1
  mode as the only CronJob controller there. The vcluster syncs the real nodes
  read-only (fake nodes get no heartbeats and turn NotReady). Its ClusterRole
  and ClusterRoleBinding carry `amae.io/e2e=cronjob`. The e2e binary comes from
  `registry.k8s.io/conformance:v1.35.6`. `tests/cronjob_stand.py` runs it.
- A nested k3s in a privileged pod. Rejected after a probe: its kubelet saw
  the host's kubepods cgroups and tried to kill host pods. The probe namespace
  was deleted at once; host pods showed no restarts.
- Run the specs on the stand itself, competing with the built-in controller.
  Rejected: a pass would not show which controller did the work.

## What the stand's kube-controller-manager would need

Read-only findings on the management cluster (`admin@workshop`,
`tenant-tainted`), nothing changed:

- The Cozystack Kubernetes application `tenant-tainted/stand`
  (`apps.cozystack.io/v1alpha1`) offers `spec.controlPlane.apiServer.extraArgs`,
  but `spec.controlPlane.controllerManager` has only `resources` and
  `resourcesPreset`.
- Its KamajiControlPlane `kubernetes-stand` has `spec.controllerManager` with
  only `resources`.
- The TenantControlPlane `kubernetes-stand` (v1.35.6, owned by the
  KamajiControlPlane) has `spec.controlPlane.deployment.extraArgs.controllerManager`
  in its CRD; only `extraArgs.apiServer` is set today.
- The flag therefore needs a `controllerManager.extraArgs` passthrough in the
  Cozystack kubernetes chart and the KamajiControlPlane, ending in
  `extraArgs.controllerManager: ["--controllers=*,bootstrapsigner,tokencleaner,-cronjob-controller"]`
  on the TenantControlPlane. Editing the TenantControlPlane directly would
  likely be reverted by its KamajiControlPlane owner.

## Namespace selector default

- [chosen] The `cronjob-batch` component sets
  `CRONJOB_BATCH_NAMESPACES=amae.io/cronjob=amae`, so installing it on a
  cluster where the built-in controller still runs touches only namespaces
  labelled on purpose. An empty value or `*` selects every namespace.
