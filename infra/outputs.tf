output "cloud_run_url" {
  description = "Deployed Travel Concierge Cloud Run service URL."
  value       = google_cloud_run_v2_service.travel_concierge.uri
}

output "runtime_service_account" {
  description = "Least-privilege runtime service account email."
  value       = google_service_account.agent_runtime.email
}
