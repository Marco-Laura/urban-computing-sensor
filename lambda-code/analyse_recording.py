import json
import math
import os

import boto3

s3 = boto3.client("s3")


def response(status_code, message):
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(message),
    }


def list_recordings(bucket):
    recordings = []
    paginator = s3.get_paginator("list_objects_v2")

    for page in paginator.paginate(Bucket=bucket, Prefix="recordings/", Delimiter="/"):
        for folder in page.get("CommonPrefixes", []):
            prefix = folder["Prefix"]
            recording_id = prefix.split("/")[1]
            objects = s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1)
            key = objects["Contents"][0]["Key"]

            with s3.get_object(Bucket=bucket, Key=key)["Body"] as body:
                batch = json.load(body)

            recordings.append({
                "recording_id": recording_id,
                "recording_label": batch.get("recording_label") or recording_id,
                "device_code": batch.get("device_code"),
                "recorded_at": batch["readings"][0][0],
            })

    recordings.sort(key=lambda recording: recording["recorded_at"], reverse=True)
    return recordings


def lambda_handler(event, context):
    headers = event.get("headers", {})
    supplied_token = headers.get("x-upload-token")

    if supplied_token != os.environ["UPLOAD_TOKEN"]:
        return response(401, {"error": "Invalid upload token"})

    try:
        data = json.loads(event["body"])
    except (KeyError, json.JSONDecodeError, TypeError):
        return response(400, {"error": "Missing or invalid JSON body"})

    if not isinstance(data, dict):
        return response(400, {"error": "Expected a JSON object"})

    bucket = os.environ["BUCKET_NAME"]

    if data.get("action") == "list_recordings":
        return response(200, {"recordings": list_recordings(bucket)})

    recording_id = data.get("recording_id")

    if not isinstance(recording_id, str) or not recording_id:
        return response(400, {"error": "Recording ID is required"})

    prefix = f"recordings/{recording_id}/"
    batches = []

    paginator = s3.get_paginator("list_objects_v2")

    for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
        for obj in page.get("Contents", []):
            with s3.get_object(Bucket=bucket, Key=obj["Key"])["Body"] as body:
                batches.append(json.load(body))

    if not batches:
        return response(404, {"error": "Recording not found"})

    batches.sort(key=lambda batch: batch["batch_number"])
    readings = []

    for batch in batches:
        readings.extend(batch["readings"])

    start_time = readings[0][1]
    vertical_readings = []
    windows = {}

    for row in readings:
        ax = row[2]
        ay = row[3]
        az = row[4]

        gx = row[5] - ax
        gy = row[6] - ay
        gz = row[7] - az
        gravity_length = math.sqrt(gx ** 2 + gy ** 2 + gz ** 2)

        vertical = (ax * gx + ay * gy + az * gz) / gravity_length
        vertical_readings.append(vertical)

        elapsed_seconds = (row[1] - start_time) / 1000
        window_number = int(elapsed_seconds // 5)

        if window_number not in windows:
            windows[window_number] = []

        windows[window_number].append(vertical)

    duration = (readings[-1][1] - start_time) / 1000
    overall_rms = math.sqrt(sum(value ** 2 for value in vertical_readings) / len(vertical_readings))
    window_results = []

    for window_number, values in windows.items():
        window_start = window_number * 5
        window_end = min(window_start + 5, duration)
        rms = math.sqrt(sum(value ** 2 for value in values) / len(values))

        window_results.append({
            "start_seconds": window_start,
            "end_seconds": window_end,
            "reading_count": len(values),
            "vertical_rms_ms2": rms,
        })

    return response(200, {
        "recording_id": recording_id,
        "recording_label": batches[0].get("recording_label"),
        "device_code": batches[0].get("device_code"),
        "reading_count": len(readings),
        "duration_seconds": duration,
        "overall_vertical_rms_ms2": overall_rms,
        "windows": window_results,
    })
