import json
import socket
import argparse
import requests
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

# ActivityWatch local API
BASE_URL = "http://localhost:5600/api/0"

# Developer tools allow-list
DEVELOPER_TOOLS = {
    "code.exe": "VS Code",
    "code": "VS Code",
    "visual studio code": "VS Code",
    "devenv.exe": "Visual Studio",
    "windowsterminal.exe": "Windows Terminal",
    "powershell.exe": "PowerShell",
    "pwsh.exe": "PowerShell",
    "cmd.exe": "Command Prompt",
    "postman.exe": "Postman",
    "postman": "Postman",
    "pycharm64.exe": "PyCharm",
    "idea64.exe": "IntelliJ IDEA",
    "bash.exe": "Git Bash",
    "mintty.exe": "Git Bash"
}

BROWSERS = {
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "chrome",
    "firefox"
}


# Send GET request to ActivityWatch
def get_api_data(endpoint, params=None):
    response = requests.get(
        f"{BASE_URL}/{endpoint}",
        params=params,
        timeout=30
    )

    response.raise_for_status()
    return response.json()


# Identify the required bucket
def find_bucket(buckets, prefix):
    matches = [
        bucket_id
        for bucket_id in buckets
        if bucket_id.startswith(prefix)
    ]

    for bucket_id in matches:
        hostname = buckets[bucket_id].get("hostname", "")

        if hostname.lower() == socket.gethostname().lower():
            return bucket_id

    if len(matches) == 1:
        return matches[0]

    if len(matches) > 1:
        raise ValueError(
            f"Multiple buckets found for {prefix}"
        )

    raise ValueError(f"Bucket not found: {prefix}")


# Retrieve events for the selected time range
def get_events(bucket_id, start_time, end_time):
    endpoint = (
        f"buckets/{quote(bucket_id, safe='')}/events"
    )

    params = {
        "start": start_time.isoformat(),
        "end": end_time.isoformat(),
        "limit": -1
    }

    return get_api_data(endpoint, params)


# Convert timestamp into datetime
def parse_timestamp(timestamp):
    return datetime.fromisoformat(
        timestamp.replace("Z", "+00:00")
    )


# Calculate event start and end time
def event_interval(event, range_start, range_end):
    start = parse_timestamp(event["timestamp"])

    duration = max(
        0, float(event.get("duration", 0))
    )

    end = start + timedelta(seconds=duration)

    start = max(start, range_start)
    end = min(end, range_end)

    if end <= start:
        return None

    return start, end


# Merge overlapping time intervals
def merge_intervals(intervals):
    merged = []

    for start, end in sorted(intervals):

        if not merged or start > merged[-1][1]:
            merged.append((start, end))

        else:
            previous_start, previous_end = merged[-1]

            merged[-1] = (
                previous_start,
                max(previous_end, end)
            )

    return merged


# Identify developer-related applications
def identify_developer_tool(event):
    data = event.get("data", {})

    app = data.get("app", "").strip().lower()
    title = data.get("title", "").lower()

    if app in DEVELOPER_TOOLS:
        return DEVELOPER_TOOLS[app]

    if app in BROWSERS:

        keywords = [
            "devtools",
            "developer tools",
            "developer toolbox"
        ]

        if any(word in title for word in keywords):
            return "Browser DevTools"

    return None


# Extract active time intervals from AFK events
def get_active_intervals(
    afk_events, range_start, range_end
):
    active_intervals = []

    for event in afk_events:

        status = event.get("data", {}).get("status")

        if status == "not-afk":

            interval = event_interval(
                event,
                range_start,
                range_end
            )

            if interval:
                active_intervals.append(interval)

    return merge_intervals(active_intervals)


# Calculate overlap with active periods
def calculate_active_seconds(
    window_start, window_end, active_intervals
):
    active_seconds = 0

    for active_start, active_end in active_intervals:

        overlap_start = max(
            window_start, active_start
        )

        overlap_end = min(
            window_end, active_end
        )

        if overlap_end > overlap_start:

            active_seconds += (
                overlap_end - overlap_start
            ).total_seconds()

    return active_seconds


# Calculate developer focus time
def calculate_focus(
    window_events,
    afk_events,
    range_start,
    range_end
):
    focus_seconds = defaultdict(float)
    app_intervals = defaultdict(list)

    active_intervals = get_active_intervals(
        afk_events,
        range_start,
        range_end
    )

    if not active_intervals:
        raise ValueError(
            "No active AFK intervals available. "
            "Cannot verify focus time."
        )

    for event in window_events:

        app_name = identify_developer_tool(event)

        if not app_name:
            continue

        interval = event_interval(
            event,
            range_start,
            range_end
        )

        if interval:
            app_intervals[app_name].append(interval)

    # Calculate active time for each application
    for app_name, intervals in app_intervals.items():

        for start, end in merge_intervals(intervals):

            active_seconds = calculate_active_seconds(
                start,
                end,
                active_intervals
            )

            focus_seconds[app_name] += active_seconds

    return focus_seconds


# Generate JSON summary
def generate_summary(
    focus_seconds,
    start_time,
    end_time
):
    applications = []

    sorted_apps = sorted(
        focus_seconds.items(),
        key=lambda item: item[1],
        reverse=True
    )

    for app_name, seconds in sorted_apps:

        if seconds > 0:

            applications.append({
                "application": app_name,
                "focused_minutes": round(
                    seconds / 60, 2
                )
            })

    total_minutes = round(
        sum(focus_seconds.values()) / 60, 2
    )

    return {
        "status": "SUCCESS",
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat(),
        "idle_time_excluded": True,
        "applications": applications,
        "total_focused_minutes": total_minutes
    }


# Display table summary
def display_table(summary):
    print("\nDEVELOPER FOCUS SUMMARY")
    print("-" * 50)

    print(f"{'Application':<30}{'Minutes':>15}")
    print("-" * 50)

    for item in summary["applications"]:

        app = item["application"]
        minutes = item["focused_minutes"]

        print(f"{app:<30}{minutes:>15.2f}")

    print("-" * 50)

    total = summary["total_focused_minutes"]

    print(f"{'Total Focused Minutes':<30}{total:>15.2f}")
    print("-" * 50)


# Main execution
def main():
    print("=" * 50)
    print("DAY 12 - DEVELOPER FOCUS TRACKER")
    print("=" * 50)

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--minutes",
        type=int,
        default=1440,
        help="Activity time range in minutes"
    )

    args = parser.parse_args()

    if args.minutes <= 0:
        parser.error("Minutes must be greater than zero")

    try:
        # Define time range
        end_time = datetime.now(timezone.utc)

        start_time = end_time - timedelta(
            minutes=args.minutes
        )

        # Discover ActivityWatch buckets
        buckets = get_api_data("buckets/")

        window_bucket = find_bucket(
            buckets,
            "aw-watcher-window_"
        )

        afk_bucket = find_bucket(
            buckets,
            "aw-watcher-afk_"
        )

        print("API Connection: SUCCESS")
        print("Window Bucket:", window_bucket)
        print("AFK Bucket:", afk_bucket)
        print("Time Range:", args.minutes, "minutes")

        # Retrieve window events
        window_events = get_events(
            window_bucket,
            start_time,
            end_time
        )

        # Retrieve AFK events
        afk_events = get_events(
            afk_bucket,
            start_time,
            end_time
        )

        print("Window Events:", len(window_events))
        print("AFK Events:", len(afk_events))

        if not window_events or not afk_events:
            print("Insufficient activity data.")
            return

        # Calculate focus time
        focus_seconds = calculate_focus(
            window_events,
            afk_events,
            start_time,
            end_time
        )

        # Generate summary
        summary = generate_summary(
            focus_seconds,
            start_time,
            end_time
        )

        # Display table
        display_table(summary)

        # Display JSON
        print("\nJSON SUMMARY")
        print(json.dumps(summary, indent=4))

        print("\nDay 12 Focus Tracking: SUCCESS")

    except requests.exceptions.ConnectionError:
        print("ERROR: ActivityWatch is not running.")

    except requests.exceptions.Timeout:
        print("ERROR: API request timed out.")

    except requests.exceptions.HTTPError as error:
        print("HTTP ERROR:", error)

    except Exception as error:
        print("ERROR:", error)


if __name__ == "__main__":
    main()