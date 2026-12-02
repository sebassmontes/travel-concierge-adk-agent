variable "project_id" {
  description = "Target Google Cloud project ID."
  type        = string
}

variable "region" {
  description = "Google Cloud region for Cloud Run, Firestore, and Vertex AI."
  type        = string
  default     = "us-central1"
}

variable "container_image" {
  description = "Container image URI built for the Travel Concierge ADK agent."
  type        = string
  default     = "gcr.io/cloudrun/hello"
}
