"""Standby route for Composio trigger events, for when the server is briefly unreachable.

  Composio -> receive (Lambda function URL) -> SNS -> deliver (Lambda) -> /api/webhook/composio

receive answers Composio at once. If the server is down, deliver fails and Lambda tries it twice
more over about three minutes; after that the event goes to the dead-letter queue. The original
signature headers travel along, so the server checks each event exactly as if it came directly.
"""
import base64
import json
import os
import urllib.request

import boto3

_KEEP = ("webhook-", "x-composio-", "content-type")
_sns = None


def _topic():
    global _sns
    _sns = _sns or boto3.client("sns")
    return _sns


def receive(event, context):
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items() if k.lower().startswith(_KEEP)}
    if not any("signature" in k for k in headers):
        return {"statusCode": 401, "body": "unsigned"}
    body = event.get("body") or ""
    if not event.get("isBase64Encoded"):
        body = base64.b64encode(body.encode()).decode()
    message = json.dumps({"headers": headers, "body": body})
    if len(message) > 250_000:  # SNS accepts up to 256 KB
        return {"statusCode": 413, "body": "too large"}
    _topic().publish(TopicArn=os.environ["TOPIC_ARN"], Message=message)
    return {"statusCode": 200, "body": "queued"}


def deliver(event, context):
    for record in event["Records"]:
        message = json.loads(record["Sns"]["Message"])
        request = urllib.request.Request(
            os.environ["BACKEND_URL"], data=base64.b64decode(message["body"]), method="POST",
            headers={"User-Agent": "cpaa-standby-relay", **message["headers"]})
        with urllib.request.urlopen(request, timeout=20) as response:  # any error makes Lambda retry
            print("delivered", response.status)
