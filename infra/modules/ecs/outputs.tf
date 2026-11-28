output "cluster_name" {
  value = aws_ecs_cluster.main.name
}

output "api_task_definition_arn" {
  value = aws_ecs_task_definition.api.arn
}

output "alb_dns_name" {
  value = aws_lb.main.dns_name
}

output "fetcher_security_group_id" {
  value = aws_security_group.fetcher.id
}

output "alb_arn_suffix" {
  value = aws_lb.main.arn_suffix
}

output "cluster_arn" {
  value = aws_ecs_cluster.main.arn
}