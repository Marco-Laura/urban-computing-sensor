const tokenInput = document.getElementById("access-token");
const loadForm = document.getElementById("load-form");
const loadButton = document.getElementById("load");
const recordingSelect = document.getElementById("recording");
const analyseButton = document.getElementById("analyse");
const liveUpdates = document.getElementById("live-updates");
const statusText = document.getElementById("status");
const results = document.getElementById("results");

const analysisUrl = "https://smmior3gfrrjvqdboovmx2xwxm0cdynk.lambda-url.eu-north-1.on.aws/";

let recordings = [];
let chart;
let timelineChart;
let refreshTimer;
let analysing = false;

function stopLiveUpdates() {
  clearTimeout(refreshTimer);
  liveUpdates.checked = false;
}

function scheduleRefresh() {
  clearTimeout(refreshTimer);

  if (liveUpdates.checked && !results.hidden && !document.hidden && !analysing) {
    refreshTimer = setTimeout(() => analyseRecording(true), 5000);
  }
}

function setStatus(message, isError = false) {
  statusText.textContent = message;
  statusText.className = isError ? "error" : "";
}

function setLoading(loading) {
  tokenInput.disabled = loading;
  loadButton.disabled = loading;
  recordingSelect.disabled = loading || recordings.length === 0;
  analyseButton.disabled = loading || recordings.length === 0;
  liveUpdates.disabled = results.hidden;
}

function recordingDate(timestamp) {
  return new Date(timestamp).toLocaleString("en-IE", {
    dateStyle: "medium",
    timeStyle: "short"
  });
}

async function request(data) {
  const response = await fetch(analysisUrl, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-upload-token": tokenInput.value
    },
    body: JSON.stringify(data)
  });

  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed");
  return result;
}

async function loadRecordings(event) {
  event.preventDefault();
  stopLiveUpdates();
  results.hidden = true;
  recordings = [];
  recordingSelect.replaceChildren();
  setLoading(true);
  setStatus("Loading recordings...");

  try {
    const data = await request({action: "list_recordings"});
    recordings = data.recordings;

    for (const recording of recordings) {
      const option = document.createElement("option");
      option.value = recording.recording_id;
      option.textContent = recording.recording_label + " (" + recording.recording_id.slice(0, 8) + ") · " +
        (recording.device_code || "Unknown device") + " · " +
        recordingDate(recording.recorded_at);
      recordingSelect.appendChild(option);
    }

    setStatus(recordings.length === 0
      ? "No recordings found. Make a recording in the collector, then load again."
      : "Loaded " + recordings.length + " recordings. Select one and click Analyse.");
  } catch (error) {
    setStatus("Could not load recordings: " + error.message, true);
  } finally {
    setLoading(false);
  }
}

function weatherValue(value, unit) {
  return value === null ? "Unavailable" : value + " " + unit;
}

function showWeather(weather) {
  document.getElementById("weather-details").hidden = !weather.available;

  if (!weather.available) {
    document.getElementById("weather-status").textContent = "Weather unavailable. " + weather.reason;
    return;
  }

  document.getElementById("weather-status").textContent =
    weather.station + " · " + (weather.condition || "Description unavailable");
  document.getElementById("weather-temperature").textContent = weatherValue(weather.temperature_c, "°C");
  document.getElementById("weather-wind").textContent = weatherValue(weather.wind_speed_knots, "knots");
  document.getElementById("weather-rainfall").textContent = weatherValue(weather.rainfall_mm, "mm");
  document.getElementById("weather-source").textContent =
    "Snapshot downloaded " + recordingDate(weather.snapshot_downloaded_at) + ", " +
    (weather.snapshot_age_seconds / 60).toFixed(1) + " minutes before the recording started.";
}

function showEvents(detection) {
  document.getElementById("event-status").textContent = detection.event_count === 0
    ? "No events detected at the " + detection.threshold_ms2 + " m/s² threshold."
    : detection.event_count + " candidate events detected using a threshold of " + detection.threshold_ms2 + " m/s².";
  document.getElementById("event-settings").textContent =
    "The threshold applies to absolute vertical acceleration. Crossings no more than " +
    detection.grouping_interval_seconds + " seconds apart are grouped together. Sampling gaps greater than " +
    detection.max_sample_gap_seconds + " seconds split groups.";

  const details = document.getElementById("event-details");
  details.hidden = detection.event_count === 0;

  const table = document.getElementById("event-values");
  table.replaceChildren();

  for (const event of detection.events) {
    const row = document.createElement("tr");

    for (const value of [event.peak_seconds.toFixed(3), event.duration_seconds.toFixed(3), event.peak_magnitude_ms2.toFixed(3)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    }

    table.appendChild(row);
  }
}

function showTimeline(data) {
  if (timelineChart) timelineChart.destroy();

  const detection = data.event_detection;
  timelineChart = new Chart(document.getElementById("timeline-chart"), {
    type: "line",
    data: {
      datasets: [{
        label: "Absolute vertical acceleration",
        data: data.timeline.map(point => ({x: point.time_seconds, y: point.vertical_magnitude_ms2})),
        borderColor: "#0071e3",
        backgroundColor: "#0071e3",
        borderWidth: 1,
        pointRadius: 0,
        spanGaps: detection.max_sample_gap_seconds
      }, {
        label: "Event threshold",
        data: [{x: 0, y: detection.threshold_ms2}, {x: data.duration_seconds, y: detection.threshold_ms2}],
        borderColor: "#c93400",
        borderWidth: 2,
        borderDash: [6, 4],
        pointRadius: 0
      }, {
        label: "Event peaks",
        data: detection.events.map(event => ({x: event.peak_seconds, y: event.peak_magnitude_ms2})),
        showLine: false,
        pointRadius: 4,
        pointHoverRadius: 6,
        backgroundColor: "#d70015",
        borderColor: "#d70015"
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      interaction: {mode: "nearest", intersect: false},
      plugins: {
        tooltip: {
          filter: (item, index, items) => {
            const eventPeak = items.some(point => point.datasetIndex === 2);
            return !eventPeak || item.datasetIndex === 2;
          },
          callbacks: {
            title: items => (items[0].datasetIndex === 2 ? "Event peak at " : "Time: ") + items[0].parsed.x.toFixed(3) + " s",
            label: item => (item.datasetIndex === 2 ? "Peak magnitude" : item.dataset.label) + ": " + item.parsed.y.toFixed(3) + " m/s²",
            afterLabel: item => item.datasetIndex === 2
              ? "Event duration: " + detection.events[item.dataIndex].duration_seconds.toFixed(3) + " s"
              : ""
          }
        }
      },
      scales: {
        x: {type: "linear", min: 0, max: data.duration_seconds, title: {display: true, text: "Time (s)"}},
        y: {beginAtZero: true, title: {display: true, text: "Absolute vertical acceleration (m/s²)"}}
      }
    }
  });
}

function showResults(data, recording) {
  document.getElementById("results-heading").textContent = recording.recording_label;
  document.getElementById("recording-details").textContent =
    (recording.device_code || "Unknown device") + " · " +
    recordingDate(recording.recorded_at);
  document.getElementById("duration").textContent = data.duration_seconds.toFixed(2) + " s";
  document.getElementById("reading-count").textContent = data.reading_count.toLocaleString("en-IE");
  document.getElementById("overall-rms").textContent = data.overall_vertical_rms_ms2.toFixed(3) + " m/s²";
  showWeather(data.weather);
  showEvents(data.event_detection);

  const table = document.getElementById("window-values");
  table.replaceChildren();
  const labels = [];

  for (const window of data.windows) {
    const label = window.start_seconds.toFixed(2) + "–" + window.end_seconds.toFixed(2);
    labels.push(label);
    const row = document.createElement("tr");

    for (const value of [label, window.reading_count, window.vertical_rms_ms2.toFixed(3)]) {
      const cell = document.createElement("td");
      cell.textContent = value;
      row.appendChild(cell);
    }

    table.appendChild(row);
  }

  if (typeof Chart === "undefined") {
    throw new Error("The chart library could not load. Refresh the page and try again.");
  }

  if (chart) chart.destroy();
  results.hidden = false;
  chart = new Chart(document.getElementById("vibration-chart"), {
    type: "bar",
    data: {
      labels: labels,
      datasets: [{
        label: "Vertical RMS (m/s²)",
        data: data.windows.map(window => window.vertical_rms_ms2),
        backgroundColor: "#0071e3"
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      animation: false,
      plugins: {legend: {display: false}},
      scales: {
        x: {title: {display: true, text: "Time window (s)"}},
        y: {beginAtZero: true, title: {display: true, text: "Vertical RMS (m/s²)"}}
      }
    }
  });
  showTimeline(data);
}

async function analyseRecording(refresh = false) {
  clearTimeout(refreshTimer);
  analysing = true;

  if (!refresh) {
    results.hidden = true;
    document.getElementById("event-details").open = false;
  }

  setLoading(true);
  setStatus(refresh ? "Updating recording..." : "Analysing recording...");

  try {
    const recording = recordings.find(recording => recording.recording_id === recordingSelect.value);
    const data = await request({recording_id: recording.recording_id});
    showResults(data, recording);
    setStatus(liveUpdates.checked
      ? "Live updates every five seconds."
      : "Analysis complete. Click Analyse to refresh, or enable live updates.");
  } catch (error) {
    stopLiveUpdates();
    if (!refresh) results.hidden = true;
    setStatus((refresh ? "Live update failed. Showing previous results: " : "Could not analyse recording: ") + error.message, true);
  } finally {
    analysing = false;
    setLoading(false);
    scheduleRefresh();
  }
}

loadForm.addEventListener("submit", loadRecordings);
analyseButton.addEventListener("click", () => analyseRecording());
liveUpdates.addEventListener("change", () => {
  scheduleRefresh();
  setStatus(liveUpdates.checked
    ? "Live updates enabled. Refreshing every five seconds."
    : "Live updates off. Click Analyse to refresh the results.");
});
document.addEventListener("visibilitychange", scheduleRefresh);
recordingSelect.addEventListener("change", () => {
  stopLiveUpdates();
  results.hidden = true;
  liveUpdates.disabled = true;
  setStatus("Click Analyse to view the selected recording.");
});
tokenInput.addEventListener("input", () => {
  stopLiveUpdates();
  results.hidden = true;
  recordings = [];
  recordingSelect.replaceChildren(new Option("Load recordings to begin", ""));
  setLoading(false);
  setStatus("Load recordings using your access token.");
});
