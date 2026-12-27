# Runbook: a payment timed out and its result is unknown

## Why it matters
A timeout does not mean the card was not charged. Trying again blindly can charge a customer
twice, and cancelling can give goods away or lose a paid order.

## What to do
Keep the reserved stock. Ask the payment provider for the state of the charge using the order
number. Confirm or cancel the order only after the answer.

## Prevent it
Send the same idempotency key with every attempt for one order, and run a daily comparison of
orders and charges.
