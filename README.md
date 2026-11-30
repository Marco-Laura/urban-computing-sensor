# Cycling Vibration Application

A browser based collector and dashboard for recording and viewing cycling vibration.

An internet connection and the upload token are needed to use the application.

## Collector Setup

1. Open the [collector](https://marco-laura.github.io/urban-computing-sensor/) on an iPhone in Safari
2. Tap Enable sensors and allow motion access
3. Enter your upload token, a recording label and a device code

## Recording

1. Tap Start, keeping Safari open and the phone awake
2. Readings upload automatically every five seconds
3. Tap Stop when finished and keep the page open until the final upload finishes
4. Select Export CSV to save a local copy before starting another recording

Switching away from Safari stops the recording. Starting again, refreshing or closing the page deletes readings held on the page. Data already uploaded is stored in AWS.

## Dashboard

1. Open the [dashboard](https://marco-laura.github.io/urban-computing-sensor/dashboard.html), or select View dashboard button in the collector
2. Enter the same upload token and select Load recordings
3. Choose a recording from the dropdown and select Analyse
4. View the summary, vibration charts and weather context. Expand View window values or View event details for the exact results
5. For an active recording, enable Live updates to refresh the results automatically

Select Load recordings again to find new recordings, or Analyse to refresh the selected recording.

Weather is collected automatically. Recordings without a suitable weather snapshot display weather as unavailable.
