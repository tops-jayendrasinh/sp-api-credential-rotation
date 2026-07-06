"""TypedDicts describing the SQS Lambda event and partial-batch-response contract.

These type the incoming SQS event records and the `batchItemFailures` response used
to report per-message failures. See AWS Lambda's partial-batch-response docs.
"""

from typing import TypedDict


class SQSRecord(TypedDict):
    messageId: str
    body: str
    receiptHandle: str


class SQSEvent(TypedDict):
    Records: list[SQSRecord]


class SQSBatchItemFailure(TypedDict):
    itemIdentifier: str


class SQSBatchResponse(TypedDict):
    batchItemFailures: list[SQSBatchItemFailure]
