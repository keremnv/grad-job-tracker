# Proposed only, outside every applied Terraform root. Create after the first successful pilot run and
# remove when the pilot pauses. Alarm on missing success, never on the shared failure metric: the daily
# collection failure holds that alarm open at the same minute and would hide a worker failure.
variable "alert_topic_arn" { type = string }

variable "sponsorship" {
  description = "Add the Workday worker alarm once sponsorship is activated."
  type        = bool
  default     = false
}

locals {
  condition_workers = merge(
    { conditions = "ConditionsSucceeded" },
    var.sponsorship ? { workday-conditions = "WorkdayConditionsSucceeded" } : {}
  )
}

resource "aws_cloudwatch_log_metric_filter" "condition_worker" {
  for_each       = local.condition_workers
  name           = "jobwatch-${each.key}-success"
  log_group_name = "/grad-jobwatch/operations"
  pattern        = "{ ($.operation = \"${each.key}\") && ($.exit_code = 0) }"
  metric_transformation {
    name      = each.value
    namespace = "JobWatch"
    value     = "1"
    # No default: a missing success must alarm.
  }
}

# 26 hourly periods without a success: a failed, killed or never-started daily run.
resource "aws_cloudwatch_metric_alarm" "condition_worker" {
  for_each            = local.condition_workers
  alarm_name          = "grad-jobwatch-${each.key}-missing"
  namespace           = "JobWatch"
  metric_name         = each.value
  statistic           = "Sum"
  period              = 3600
  evaluation_periods  = 26
  datapoints_to_alarm = 26
  comparison_operator = "LessThanThreshold"
  threshold           = 1
  treat_missing_data  = "breaching"
  alarm_actions       = [var.alert_topic_arn]
  ok_actions          = [var.alert_topic_arn]
}
