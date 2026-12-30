{{- define "amae-workbench.labels" -}}
app.kubernetes.io/name: amae-workbench
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{- /* Reference to the artifact of a component of this same repository. */ -}}
{{- define "amae-workbench.artifact" -}}
{{- printf "%s-%s" .root.Values.artifactPrefix .component -}}
{{- end }}
