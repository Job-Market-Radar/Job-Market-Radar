variable "alb_arn_suffix" {
  type = string
}

variable "cluster_arn" {
  type = string
}

variable "db_identifier" {
  type    = string
  default = "jmr-db"
}