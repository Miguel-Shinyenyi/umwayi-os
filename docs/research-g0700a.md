# Research G-0700a: limits that end work

## Purpose

Find how proven systems end retried work without a person, and apply it to the fix cap and the gap queue. Linked from [panel.md](panel.md). Audit: [limits-audit.md](limits-audit.md).

## Current state

Fetched 2026-12-26.

1. Kubernetes Job, https://kubernetes.io/docs/concepts/workloads/controllers/job/ (fetched). Quote: "Note that a Job's `.spec.activeDeadlineSeconds` takes precedence over its `.spec.backoffLimit`." Also "The `.spec.backoffLimit` is set by default to 6" and `FailJob`: "the Pod's job should be marked as Failed and all running Pods should be terminated." Emulated: a limit ends in a terminal state, never in a wait for a person. Not emulated: exponential back-off delay (umwayi retries per slice).
2. Amazon SQS dead-letter queues, https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html (fetched). Quote: "The `maxReceiveCount` is the number of times a consumer can receive a message from a source queue before it is moved to a dead-letter queue." Emulated: the wait file `.umwayi/auditor.json` and `gap-waits.json` hold items beyond the cap, oldest first, and nothing is deleted. Not emulated: a separate dead-letter store with redrive.
3. GitHub merge queue: unfetched, not used as evidence.

## Decisions log

- Fix cap hand off: terminal named answer (`Chain end`) after the retries, as a Job reaches Failed after `backoffLimit`.
- Auditor held findings: wait file served oldest first, as a queue holds messages.

## Open questions

See the last section of limits-audit.md.
