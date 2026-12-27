# Runbook: expired certificates and credentials

## Symptoms
All calls to one system begin to fail at one exact moment, often at midnight, without any
deploy. Errors mention a handshake, an expired certificate, or status 401 or 403.

## Fix
Renew the certificate or rotate the credential, then reload the service. Never switch off
certificate checks to get past the error.

## Prevent it
Alert thirty days before expiry, and keep a list of every credential with its owner.
