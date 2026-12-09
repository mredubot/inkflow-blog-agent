output "cloud_run_service_url" {
  description = "HTTPS endpoint of the deployed InkFlow ADK Cloud Run service."
  value       = google_cloud_run_v2_service.inkflow_api.uri
}

output "runtime_service_account_email" {
  description = "Least-privilege service account email assigned to the InkFlow runtime."
  value       = google_service_account.inkflow_runtime.email
}

output "cloud_sql_connection_name" {
  description = "Cloud SQL connection string for ADK DatabaseSessionService."
  value       = google_sql_database_instance.sessions.connection_name
}

output "agent_engine_staging_bucket" {
  description = "GCS staging bucket URI for `adk deploy agent_engine`."
  value       = "gs://${google_storage_bucket.agent_engine_staging.name}"
}

output "secret_manager_ids" {
  description = "Secret Manager resource IDs created for InkFlow runtime credentials."
  value       = sort(keys(google_secret_manager_secret.runtime_secrets))
}
