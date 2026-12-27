# Runbook: an alert fires but nothing is wrong

## Check it is really healthy
Look at error rate, response time and request count in every service, before and after the
alert. No traffic at all is not healthy: a service with no requests also shows no errors.

## Likely reasons
The alert rule may use a very short window, count customer mistakes such as an unknown product
as failures, or read delayed data.

## What to do
Close the alert with a short note and tell the owner of the rule. Change nothing in the
services.
