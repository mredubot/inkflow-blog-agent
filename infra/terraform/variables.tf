variable "project_id" {
  description = "Google Cloud project ID where InkFlow resources will be provisioned."
  type        = string
}

variable "region" {
  description = "Primary Google Cloud region for Vertex AI, Cloud Run, Cloud SQL, and Artifact Registry."
  type        = string
  default     = "us-central1"
}

variable "environment" {
  description = "Deployment environment label (dev, staging, prod)."
  type        = string
  default     = "dev"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod."
  }
}

variable "service_name" {
  description = "Base name applied to Cloud Run, Service Account, and Artifact Registry resources."
  type        = string
  default     = "inkflow-blog-agent"
}

variable "container_image" {
  description = "Container image URI for the InkFlow ADK API server deployed to Cloud Run."
  type        = string
  default     = "us-central1-docker.pkg.dev/REPLACE_PROJECT/inkflow-blog-agent/inkflow:latest"
}

variable "cloud_sql_tier" {
  description = "Cloud SQL PostgreSQL machine tier backing ADK DatabaseSessionService."
  type        = string
  default     = "db-f1-micro"
}

variable "enable_cloud_dlp" {
  description = "Enable Google Cloud Sensitive Data Protection (DLP) API in runtime environment."
  type        = bool
  default     = true
}

variable "enable_cloud_trace" {
  description = "Enable OpenTelemetry export to Google Cloud Trace."
  type        = bool
  default     = true
}
