# The compiler builds the scheduler and the operators; the image carries
# them with kubectl, through which they talk to the cluster themselves.
FROM alpine:3.20 AS build
RUN apk add --no-cache build-base
WORKDIR /src
COPY . .
RUN make && make test && mkdir -p /out \
 && bin/tc amaenetes.amae -o /out/amaenetes \
 && bin/tc kube/parting.amae -o /out/parting \
 && bin/tc kube/counsel.amae -o /out/counsel \
 && bin/tc kube/mediator.amae -o /out/mediator \
 && bin/tc operators/cronjob.amae -o /out/cronjob \
 && bin/tc operators/external-dns.amae -o /out/external-dns-core \
 && bin/tc operators/acme.amae -o /out/acme \
 && bin/tc operators/postgres.amae -o /out/postgres \
 && bin/tc operators/helm.amae -o /out/helm-controller \
 && cp build/tc-core /out/tc-core

FROM alpine/k8s:1.35.9
RUN apk add --no-cache openssl curl jq bind-tools python3 py3-yaml git tzdata \
 && openssl version && curl --version && jq --version && command -v helm && command -v nsupdate && command -v dig \
 && test -f /usr/share/zoneinfo/Europe/Berlin
COPY --from=build /out /opt/amae/bin
COPY tools/helm_io.py tools/helm_leader.py /opt/amae/bin/
COPY bin/external-dns /opt/amae/bin/external-dns
ENV HOME=/tmp
