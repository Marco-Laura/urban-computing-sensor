import csv
import io
import json
import math
import os
from datetime import datetime, timedelta, timezone

import boto3

s3 = boto3.client("s3")

WEATHER_STATION = "Dublin"
MAX_WEATHER_AGE_SECONDS = 3600
EVENT_THRESHOLD_MS2 = 15
EVENT_GROUP_SECONDS = 0.2
MAX_SAMPLE_GAP_SECONDS = 0.1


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


def weather_number(value):
    value = value.strip()
    if value in ("", "-"):
        return None
    return float(value)


def match_weather(bucket, recorded_at):
    recording_time = datetime.fromisoformat(recorded_at.replace("Z", "+00:00")).astimezone(timezone.utc)
    oldest_time = recording_time - timedelta(seconds=MAX_WEATHER_AGE_SECONDS)
    dates = {oldest_time.strftime("%Y-%m-%d"), recording_time.strftime("%Y-%m-%d")}
    snapshot_key = None
    snapshot_time = None
    paginator = s3.get_paginator("list_objects_v2")

    for date in dates:
        for page in paginator.paginate(Bucket=bucket, Prefix=f"weather/{date}/"):
            for obj in page.get("Contents", []):
                downloaded_at = datetime.strptime(obj["Key"], "weather/%Y-%m-%d/%H-%M-%S.csv")
                downloaded_at = downloaded_at.replace(tzinfo=timezone.utc)

                if oldest_time <= downloaded_at <= recording_time:
                    if snapshot_time is None or downloaded_at > snapshot_time:
                        snapshot_key = obj["Key"]
                        snapshot_time = downloaded_at

    if snapshot_key is None:
        return {
            "available": False,
            "station": WEATHER_STATION,
            "reason": "No weather snapshot in the hour before this recording.",
        }

    with s3.get_object(Bucket=bucket, Key=snapshot_key)["Body"] as body:
        weather_csv = body.read().decode("utf-8-sig")

    for row in csv.DictReader(io.StringIO(weather_csv)):
        if row["Station"].strip() == WEATHER_STATION:
            condition = row["Weather"].strip()
            wind_direction = row["Wind Direction"].strip()

            return {
                "available": True,
                "station": WEATHER_STATION,
                "snapshot_key": snapshot_key,
                "snapshot_downloaded_at": snapshot_time.isoformat(),
                "snapshot_age_seconds": (recording_time - snapshot_time).total_seconds(),
                "temperature_c": weather_number(row["Temperature (ºC)"]),
                "condition": None if condition in ("", "-") else condition,
                "wind_speed_knots": weather_number(row["Wind Speed (Kts)"]),
                "wind_gust_knots": weather_number(row["Wind Gust (Kts)"]),
                "wind_direction": None if wind_direction in ("", "-") else wind_direction,
                "humidity_percent": weather_number(row["Humidity (%)"]),
                "rainfall_mm": weather_number(row["Rainfall (mm)"]),
                "pressure_hpa": weather_number(row["Pressure (hPa)"]),
            }

    return {
        "available": False,
        "station": WEATHER_STATION,
        "snapshot_key": snapshot_key,
        "reason": "The matched weather snapshot has no Dublin station row.",
    }


def detect_events(elapsed_times, vertical_readings):
    events = []
    current_event = None
    previous_time = None

    for time, vertical in zip(elapsed_times, vertical_readings):
        if previous_time is not None and time > previous_time + MAX_SAMPLE_GAP_SECONDS:
            current_event = None

        magnitude = abs(vertical)

        if magnitude >= EVENT_THRESHOLD_MS2:
            if current_event is None or time > current_event["end_seconds"] + EVENT_GROUP_SECONDS:
                current_event = {
                    "start_seconds": time,
                    "end_seconds": time,
                    "peak_seconds": time,
                    "peak_magnitude_ms2": magnitude,
                }
                events.append(current_event)
            else:
                current_event["end_seconds"] = time

                if magnitude > current_event["peak_magnitude_ms2"]:
                    current_event["peak_seconds"] = time
                    current_event["peak_magnitude_ms2"] = magnitude

        previous_time = time

    for event in events:
        event["duration_seconds"] = event["end_seconds"] - event["start_seconds"]

    return events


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
    elapsed_times = []
    vertical_readings = []
    timeline = []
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
        elapsed_times.append(elapsed_seconds)
        timeline.append({
            "time_seconds": elapsed_seconds,
            "vertical_magnitude_ms2": abs(vertical),
        })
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

    events = detect_events(elapsed_times, vertical_readings)

    return response(200, {
        "recording_id": recording_id,
        "recording_label": batches[0].get("recording_label"),
        "device_code": batches[0].get("device_code"),
        "reading_count": len(readings),
        "duration_seconds": duration,
        "overall_vertical_rms_ms2": overall_rms,
        "windows": window_results,
        "timeline": timeline,
        "weather": match_weather(bucket, readings[0][0]),
        "event_detection": {
            "threshold_ms2": EVENT_THRESHOLD_MS2,
            "grouping_interval_seconds": EVENT_GROUP_SECONDS,
            "max_sample_gap_seconds": MAX_SAMPLE_GAP_SECONDS,
            "event_count": len(events),
            "events": events,
        },
    })
