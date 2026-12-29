# ACME: questions where the request and the stand disagree

## HTTP-01 through Ingress and Gateway API on the stand

The brief asks for stand scenarios of HTTP-01 through an Ingress and through a
Gateway API HTTPRoute. The stand has no IngressClass, serves no
`gateway.networking.k8s.io` API and has no GatewayClass
(`logs/acme/routing-check.txt`), so nothing would route a challenge request to
the solver Service.

- [chosen] Record both scenarios as SKIP with that evidence; cover the Ingress
  and HTTPRoute objects with the fake-kubectl tests in
  `tests/test_acme_solvers.py`, and leave installing an ingress controller or a
  Gateway implementation on the shared stand out (a cluster-wide change).
- Install ingress-nginx or Envoy Gateway on the stand for the run.

## cert-manager compatibility

- [chosen] Serve `cert-manager.io/v1` Certificate, Issuer and ClusterIssuer
  from labelled CRDs (`deploy/components/cert-manager-compat`) and reconcile
  them natively; refuse to touch CRDs a real cert-manager owns (no label).
- Convert cert-manager objects into `acme.amae.io` ones. Rejected: users and
  `cmctl` read status from the cert-manager objects themselves.

## Ed25519 on Pebble

Pebble 2.8.0 accepts only RSA and ECDSA CSR signatures
(`goodSignatureAlgorithms` in `wfe/wfe.go`), as Let's Encrypt does, so an
Ed25519 Certificate fails at finalize with FinalizeFailed on the stand.

- [chosen] The stand scenario for cert-manager.io objects uses ECDSA P-384;
  Ed25519 stays covered by the local ACME peer in `tests/test_acme.py`.
