{{- define "amaenetes.image" -}}
{{ .Values.image.repository }}:{{ .Values.image.tag }}
{{- end }}

{{- /* Restarts external-dns when its credentials change: envFrom is read only at start. */ -}}
{{- define "amaenetes.credentialsChecksum" -}}
{{ .Values.operators.externalDNS.credentials | toJson | sha256sum | trunc 16 }}
{{- end }}
