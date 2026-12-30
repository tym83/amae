# The Amaenetes catalog for Cozystack.
#
# The unit of installation is a whole repository, not a single package: the
# things inside are built and tested together. There is one repository,
# amaenetes, with its own OCI artifact and its own meta-index entry.

COZYPKG ?= /tmp/cozypkg
REGISTRY ?= ghcr.io/tym83/amae
TAG      ?= v0.1.0
REPOS    := amaenetes

.PHONY: help check validate gen search push

help:
	@echo "  make check      all catalog checks (including mutations)"
	@echo "  make validate   only the standard Cozystack validator"
	@echo "  make gen        regenerate the tenant-cluster chart from deploy/ and the catalog definitions"
	@echo "  make search     show the meta-index as cozypkg sees it"
	@echo "  make push       push the repository to OCI (needs your own REGISTRY=)"

check:
	@python3 tools/check.py

# --helm-lint stays off: helm treats an icon path like /logos/amaenetes.svg as
# an error, but that is Cozystack's own convention (hack/update-crd.sh
# resolves such a path into the chart).
validate:
	@for r in $(REPOS); do \
	  echo "── repos/$$r"; \
	  $(COZYPKG) validate repos/$$r || exit 1; \
	done

gen:
	@python3 tools/gen-components.py
	@for d in repos/*/packages/system/*-rd; do \
	  echo "── $$d"; python3 tools/gen-appdefs.py "$$d" || exit 1; \
	done

search:
	@$(COZYPKG) search --index index

push:
	@for r in $(REPOS); do \
	  echo "── repos/$$r -> oci://$(REGISTRY)/$$r:$(TAG)"; \
	  $(COZYPKG) push oci://$(REGISTRY)/$$r:$(TAG) --path repos/$$r || exit 1; \
	done
