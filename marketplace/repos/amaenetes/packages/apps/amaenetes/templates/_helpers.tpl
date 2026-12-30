{{- define "amaenetes.labels" -}}
app.kubernetes.io/name: amaenetes
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- define "amaenetes.kubeconfigSecret" -}}
{{- .Values.kubeconfigSecret | default (printf "kubernetes-%s-admin-kubeconfig" .Values.cluster) -}}
{{- end }}
