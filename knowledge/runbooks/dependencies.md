# Calls between services and to outside providers

## A dependency cannot be reached
Connection refused means nothing listens at that address. Check whether the target service is
healthy and receiving traffic. If it is healthy but idle, the caller is probably using a wrong
address, so compare its configuration with the last working version.

## A dependency is slow
Timeouts in the caller with successful but slow requests in the target mean the target, or
something it calls, is slow. Follow one trace to find the slowest step. If the slow step belongs
to an outside provider, no rollback helps: contact the provider and consider a shorter timeout.
