# Runbook: requests fail because a value is missing from reference data

## Symptoms
Only some requests fail, and the failures share one attribute such as a country, tax class or
product type. Others work normally. The error is a failed lookup.

## Diagnose
Group failures by their attributes to find what they share. Then compare the current data file
with the previous version and look for removed entries.

## Fix
Restore the previous data version, then correct the source. Add a check that refuses a data
release with fewer entries than the last one.
