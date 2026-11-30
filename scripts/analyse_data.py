import csv
import math
from pathlib import Path

EVENT_THRESHOLD_MS2 = 15
EVENT_GROUP_SECONDS = 0.2
MAX_SAMPLE_GAP_SECONDS = 0.1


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


print("2: Smooth road test")
print("3: Cobblestones test")
user = input("Select recording (2 or 3): ")

if user == "2":
    csv_file = "user-2.csv"
    recording_label = "Smooth road test"
elif user == "3":
    csv_file = "user-3.csv"
    recording_label = "Cobblestones test"
else:
    print("Please choose 2 or 3.")
    raise SystemExit

script_folder = Path(__file__).resolve().parent

with open(script_folder / csv_file, newline="") as file:
    readings = list(csv.DictReader(file))

start_time = float(readings[0]["elapsed_ms"])
elapsed_times = []
vertical_readings = []
windows = {}

for row in readings:
    ax = float(row["ax_ms2"])
    ay = float(row["ay_ms2"])
    az = float(row["az_ms2"])

    # The difference between the two sensor outputs estimates gravity.
    gx = float(row["ax_including_gravity_ms2"]) - ax
    gy = float(row["ay_including_gravity_ms2"]) - ay
    gz = float(row["az_including_gravity_ms2"]) - az
    gravity_length = math.sqrt(gx ** 2 + gy ** 2 + gz ** 2)

    # Project the gravity-free acceleration onto the gravity direction.
    vertical = (ax * gx + ay * gy + az * gz) / gravity_length
    vertical_readings.append(vertical)

    elapsed_seconds = (float(row["elapsed_ms"]) - start_time) / 1000
    elapsed_times.append(elapsed_seconds)
    window_number = int(elapsed_seconds // 5)

    if window_number not in windows:
        windows[window_number] = []

    windows[window_number].append(vertical)

duration = (float(readings[-1]["elapsed_ms"]) - start_time) / 1000
overall_rms = math.sqrt(sum(value ** 2 for value in vertical_readings) / len(vertical_readings))

print()
print("Recording:", recording_label)
print("Readings:", len(readings))
print(f"Duration: {duration:.2f} seconds")
print(f"Overall vertical RMS: {overall_rms:.3f} m/s^2")
print()
print("Five-second windows (the final window may be shorter):")
print("Start (s)   End (s)   Readings   Vertical RMS (m/s^2)")

for window_number, values in windows.items():
    window_start = window_number * 5
    window_end = min(window_start + 5, duration)
    rms = math.sqrt(sum(value ** 2 for value in values) / len(values))

    print(f"{window_start:9.2f} {window_end:9.2f} {len(values):10d} {rms:22.3f}")

events = detect_events(elapsed_times, vertical_readings)

print()
print("Candidate high-vibration events:", len(events))
print(f"Threshold: {EVENT_THRESHOLD_MS2} m/s^2; grouping interval: {EVENT_GROUP_SECONDS} s")
print(f"Sampling gaps over {MAX_SAMPLE_GAP_SECONDS} s split events.")
print("Start (s)   End (s)   Duration (s)   Peak time (s)   Peak magnitude (m/s^2)")

for event in events:
    print(f"{event['start_seconds']:9.3f} {event['end_seconds']:9.3f} "
          f"{event['duration_seconds']:14.3f} {event['peak_seconds']:15.3f} "
          f"{event['peak_magnitude_ms2']:24.3f}")
