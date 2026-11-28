import csv
import json
import time
import uuid
from getpass import getpass
from pathlib import Path
from urllib.request import Request, urlopen

UPLOAD_URL = "https://lcljwqsq6ej6gyt6nwu4ahbq7m0cgbbm.lambda-url.eu-north-1.on.aws/"


print("2: Smooth road test (device-2)")
print("3: Cobblestones test (device-3)")
user = input("Select user (2 or 3): ")

if user == "2":
    csv_file = "user-2.csv"
    recording_label = "Smooth road test"
    device_code = "device-2"
elif user == "3":
    csv_file = "user-3.csv"
    recording_label = "Cobblestones test"
    device_code = "device-3"
else:
    print("Please choose 2 or 3.")
    raise SystemExit

script_folder = Path(__file__).resolve().parent
readings = []

with open(script_folder / csv_file, newline="") as file:
    reader = csv.reader(file)
    next(reader)

    for row in reader:
        reading = [row[0]]

        for value in row[1:]:
            reading.append(float(value) if value else "")

        readings.append(reading)

token = getpass("Upload token: ")
recording_id = str(uuid.uuid4())

print("Recording ID:", recording_id)
print("Device code:", device_code)
print("Readings to upload:", len(readings))

for batch_number, start in enumerate(range(0, len(readings), 300)):
    batch = readings[start:start + 300]
    time.sleep(len(batch) / 60)

    data = {
        "recording_id": recording_id,
        "recording_label": recording_label,
        "device_code": device_code,
        "batch_number": batch_number,
        "readings": batch,
    }

    request = Request(
        UPLOAD_URL,
        data=json.dumps(data).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-upload-token": token,
        },
        method="POST",
    )

    with urlopen(request, timeout=15) as response:
        response.read()

    print(f"Batch {batch_number}: uploaded {len(batch)} readings")

print(f"Finished: {len(readings)} readings uploaded.")
