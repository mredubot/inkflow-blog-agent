# ==============================================================================
# InkFlow Blog Agent - Google Cloud Infrastructure as Code (Terraform)
# Provisions least-privilege IAM, Secret Manager containers, Cloud SQL session
# persistence, Vertex AI Agent Engine staging bucket, Artifact Registry,
# Cloud Run v2 runtime, and Cloud Monitoring alerting.
# ==============================================================================

locals {
  common_labels = {
    app         = var.service_name
    environment = var.environment
    managed_by  = "terraform"
  }

  required_apis = toset([
    "aiplatform.googleapis.com",
    "artifactregistry.googleapis.com",
    "cloudbuild.googleapis.com",
    "dlp.googleapis.com",
    "logging.googleapis.com",
    "modelarmor.googleapis.com",
    "monitoring.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "sqladmin.googleapis.com",
    "cloudtrace.googleapis.com",
  ])

  secret_ids = toset([
    "inkflow-gemini-api-key",
    "inkflow-session-db-url",
    "inkflow-cms-api-token",
    "inkflow-social-api-token",
  ])
}

# ------------------------------------------------------------------------------
# 1. Enable Required Google Cloud APIs
# ------------------------------------------------------------------------------
resource "google_project_service" "required" {
  for_each           = local.required_apis
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# ------------------------------------------------------------------------------
# 2. Dedicated Least-Privilege Runtime Service Account & IAM Bindings
# ------------------------------------------------------------------------------
resource "google_service_account" "inkflow_runtime" {
  account_id   = "${var.service_name}-${var.environment}"
  display_name = "InkFlow ADK Runtime (${var.environment})"
  description  = "Least-privilege identity for InkFlow Cloud Run and Vertex AI Agent Engine."
}

locals {
  runtime_roles = toset([
    "roles/aiplatform.user",
    "roles/cloudsql.client",
    "roles/cloudtrace.agent",
    "roles/dlp.user",
    "roles/logging.logWriter",
    "roles/modelarmor.user",
    "roles/monitoring.metricWriter",
    "roles/secretmanager.secretAccessor",
  ])
}

resource "google_project_iam_member" "runtime_roles" {
  for_each = local.runtime_roles
  project  = var.project_id
  role     = each.value
  member   = "serviceAccount:${google_service_account.inkflow_runtime.email}"
}

# ------------------------------------------------------------------------------
# 3. Artifact Registry for Container Images
# ------------------------------------------------------------------------------
resource "google_artifact_registry_repository" "inkflow" {
  location      = var.region
  repository_id = var.service_name
  description   = "Container images for the InkFlow ADK multi-agent service."
  format        = "DOCKER"
  labels        = local.common_labels

  depends_on = [google_project_service.required]
}

# ------------------------------------------------------------------------------
# 4. Secret Manager Containers (Populate Versions Out-of-Band; Zero Hardcoded Keys)
# ------------------------------------------------------------------------------
resource "google_secret_manager_secret" "runtime_secrets" {
  for_each  = local.secret_ids
  secret_id = each.value
  labels    = local.common_labels

  replication {
    auto {}
  }

  depends_on = [google_project_service.required]
}

# ------------------------------------------------------------------------------
# 5. Cloud SQL PostgreSQL for ADK DatabaseSessionService
# ------------------------------------------------------------------------------
resource "google_sql_database_instance" "sessions" {
  name                = "${var.service_name}-sessions-${var.environment}"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = var.environment == "prod"

  settings {
    tier = var.cloud_sql_tier
    backup_configuration {
      enabled                        = true
      point_in_time_recovery_enabled = var.environment == "prod"
    }
    ip_configuration {
      ipv4_enabled = true
    }
    user_labels = local.common_labels
  }

  depends_on = [google_project_service.required]
}

resource "google_sql_database" "adk_sessions" {
  name     = "inkflow_sessions"
  instance = google_sql_database_instance.sessions.name
}

# ------------------------------------------------------------------------------
# 6. Staging Bucket for Vertex AI Agent Engine (`adk deploy agent_engine`)
# ------------------------------------------------------------------------------
resource "google_storage_bucket" "agent_engine_staging" {
  name                        = "${var.project_id}-${var.service_name}-staging-${var.environment}"
  location                    = var.region
  uniform_bucket_level_access = true
  force_destroy               = var.environment != "prod"
  labels                      = local.common_labels

  versioning {
    enabled = true
  }
}

resource "google_storage_bucket_iam_member" "runtime_staging_access" {
  bucket = google_storage_bucket.agent_engine_staging.name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.inkflow_runtime.email}"
}

# ------------------------------------------------------------------------------
# 7. Cloud Run v2 Service Hosting ADK API Server
# ------------------------------------------------------------------------------
resource "google_cloud_run_v2_service" "inkflow_api" {
  name                = "${var.service_name}-${var.environment}"
  location            = var.region
  deletion_protection = var.environment == "prod"
  labels              = local.common_labels

  template {
    service_account = google_service_account.inkflow_runtime.email

    scaling {
      min_instance_count = var.environment == "prod" ? 1 : 0
      max_instance_count = 5
    }

    volumes {
      name = "cloudsql"
      cloud_sql_instance {
        instances = [google_sql_database_instance.sessions.connection_name]
      }
    }

    containers {
      image = var.container_image

      resources {
        limits = {
          cpu    = "2"
          memory = "2Gi"
        }
      }

      volume_mounts {
        name       = "cloudsql"
        mount_path = "/cloudsql"
      }

      env {
        name  = "INKFLOW_ENV"
        value = var.environment
      }
      env {
        name  = "GOOGLE_CLOUD_PROJECT"
        value = var.project_id
      }
      env {
        name  = "GOOGLE_CLOUD_LOCATION"
        value = var.region
      }
      env {
        name  = "GOOGLE_GENAI_USE_VERTEXAI"
        value = "TRUE"
      }
      env {
        name  = "INKFLOW_SECRET_BACKEND"
        value = "gcp_secret_manager"
      }
      env {
        name  = "INKFLOW_ENABLE_CLOUD_DLP"
        value = tostring(var.enable_cloud_dlp)
      }
      env {
        name  = "INKFLOW_ENABLE_CLOUD_TRACE"
        value = tostring(var.enable_cloud_trace)
      }
      env {
        name = "INKFLOW_SESSION_DB_URL"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.runtime_secrets["inkflow-session-db-url"].secret_id
            version = "latest"
          }
        }
      }
    }
  }

  depends_on = [
    google_project_service.required,
    google_project_iam_member.runtime_roles,
  ]
}

# ------------------------------------------------------------------------------
# 8. Cloud Monitoring Alert Policy for Runtime Tool / Guardrail Errors
# ------------------------------------------------------------------------------
resource "google_monitoring_alert_policy" "inkflow_error_rate" {
  display_name = "InkFlow High Error Rate (${var.environment})"
  combiner     = "OR"
  enabled      = true

  conditions {
    display_name = "Cloud Run 5xx error count exceeds threshold"
    condition_threshold {
      filter          = "resource.type = \"cloud_run_revision\" AND resource.labels.service_name = \"${google_cloud_run_v2_service.inkflow_api.name}\" AND metric.type = \"run.googleapis.com/request_count\" AND metric.labels.response_code_class = \"5xx\""
      duration        = "300s"
      comparison      = "COMPARISON_GT"
      threshold_value = 5

      aggregations {
        alignment_period   = "60s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }

  depends_on = [google_project_service.required]
}
