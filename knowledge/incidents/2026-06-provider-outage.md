# Incident: card payments took too long, June 2026

## What happened
Most checkouts ended with a timeout for fifty minutes. A routine release of the payments service
had gone out four minutes earlier.

## Cause
The card processor had a regional problem, confirmed later on its status page. The release was
unrelated.

## Lessons
Rolling the release back changed nothing and delayed the call to the provider. Eleven customers
were charged twice because orders were repeated by hand.
