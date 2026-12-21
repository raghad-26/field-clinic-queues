"""
Performance and failure experiments for the Field Clinic system.

Run this script while the Docker Compose stack is running:

    python scripts/experiment.py --scenario all

Scenarios:
  normal        50 queue-read requests and 10 bookings under normal conditions
  latency       50 queue-read requests with 200 ms artificial latency
  clinic-down   stop clinic_service, measure booking failures, restart and
                retry the same idempotency keys
  consumer-down stop notification_consumer, book turns, verify notifications
                are delayed and processed after the consumer restarts

The script uses Docker Compose commands to stop/start containers and writes a
JSON report to docs/experiment_results.json. All data is synthetic.
"""

import argparse
import json
import math
import os
import statistics
import subprocess
import sys
import time
import uuid
from datetime import date, timedelta
from pathlib import Path

import httpx


ROOT = Path(__file__).resolve().parent.parent
CLINIC_URL = "http://localhost:8003"
QUEUE_URL = "http://localhost:8001"
NOTIFICATION_URL = "http://localhost:8002"
CLINIC_ID = "EXPERIMENT_CLINIC"
BOOKING_DATE = (date.today() + timedelta(days=7)).isoformat()
DEFAULT_OUTPUT = ROOT / "docs" / "experiment_results.json"

client = httpx.Client(timeout=15.0)


def run_compose(args, env=None, check=True):
    command = ["docker", "compose", *args]
    process_env = os.environ.copy()
    if env:
        process_env.update(env)

    result = subprocess.run(
        command,
        cwd=ROOT,
        env=process_env,
        capture_output=True,
        text=True,
    )

    if check and result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(command)}\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )

    return result


def wait_for_url(url, timeout=90, interval=1.0):
    deadline = time.time() + timeout
    last_error = None

    while time.time() < deadline:
        try:
            response = client.get(url)
            if response.status_code == 200:
                return True
        except httpx.RequestError as error:
            last_error = error
        time.sleep(interval)

    raise RuntimeError(f"Service did not become ready at {url}: {last_error}")


def percentile(values, percent):
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * (percent / 100)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction


def summarize(samples, statuses, errors):
    return {
        "total_requests": len(samples) + len(errors),
        "successful_requests": sum(
            1 for status in statuses if 200 <= status < 300
        ),
        "status_counts": {
            str(code): statuses.count(code)
            for code in sorted(set(statuses))
        },
        "transport_errors": len(errors),
        "average_ms": round(statistics.mean(samples), 2) if samples else None,
        "p50_ms": round(percentile(samples, 50), 2) if samples else None,
        "p95_ms": round(percentile(samples, 95), 2) if samples else None,
        "min_ms": round(min(samples), 2) if samples else None,
        "max_ms": round(max(samples), 2) if samples else None,
    }


def timed_request(method, url, **kwargs):
    start = time.perf_counter()
    try:
        response = client.request(method, url, **kwargs)
        elapsed_ms = (time.perf_counter() - start) * 1000
        return elapsed_ms, response, None
    except httpx.RequestError as error:
        elapsed_ms = (time.perf_counter() - start) * 1000
        return elapsed_ms, None, str(error)


def ensure_experiment_clinic():
    response = client.post(
        f"{CLINIC_URL}/clinics",
        json={
            "clinic_id": CLINIC_ID,
            "name": "Experiment Clinic",
            "location": "Synthetic Test Area",
            "description": "Synthetic clinic used by the experiment script",
        },
    )
    if response.status_code not in (201, 409):
        raise RuntimeError(f"Could not create clinic: {response.text}")

    response = client.patch(
        f"{CLINIC_URL}/clinics/{CLINIC_ID}",
        json={"is_active": True},
    )
    if response.status_code != 200:
        raise RuntimeError(f"Could not activate clinic: {response.text}")

    for weekday in range(7):
        response = client.post(
            f"{CLINIC_URL}/clinics/{CLINIC_ID}/working-hours",
            json={
                "weekday": weekday,
                "open_time": "00:00:00",
                "close_time": "23:59:59",
                "is_closed": False,
            },
        )
        if response.status_code not in (200, 201):
            raise RuntimeError(
                f"Could not set working hours: {response.text}"
            )


def measure_queue_reads(count):
    samples, statuses, errors = [], [], []
    url = f"{QUEUE_URL}/queues/{CLINIC_ID}"
    params = {"booking_date": BOOKING_DATE}

    for _ in range(count):
        elapsed_ms, response, error = timed_request(
            "GET", url, params=params
        )
        if error is not None:
            errors.append(error)
        else:
            samples.append(elapsed_ms)
            statuses.append(response.status_code)

    return summarize(samples, statuses, errors)


def book_turn(patient_id, idempotency_key):
    return timed_request(
        "POST",
        f"{QUEUE_URL}/queues/book",
        json={
            "patient_id": patient_id,
            "clinic_id": CLINIC_ID,
            "booking_date": BOOKING_DATE,
        },
        headers={"Idempotency-Key": idempotency_key},
    )


def scenario_normal(run_id, count):
    samples, statuses, errors = [], [], []
    booking_ids = []

    for index in range(10):
        elapsed_ms, response, error = book_turn(
            f"EXP-N-{run_id}-{index}",
            f"exp-normal-{run_id}-{index}",
        )
        if error is not None:
            errors.append(error)
        else:
            samples.append(elapsed_ms)
            statuses.append(response.status_code)
            if response.status_code == 201:
                booking_ids.append(response.json()["id"])

    return {
        "queue_reads": measure_queue_reads(count),
        "bookings": summarize(samples, statuses, errors),
        "created_booking_ids": booking_ids,
    }


def scenario_latency(run_id, count, latency_seconds=0.2):
    try:
        run_compose(
            [
                "up", "-d", "--no-deps", "--force-recreate",
                "queue_service",
            ],
            env={"QUEUE_LATENCY_SECONDS": str(latency_seconds)},
        )
        wait_for_url(f"{QUEUE_URL}/")
        result = measure_queue_reads(count)
        result["injected_latency_ms"] = latency_seconds * 1000
        return result
    finally:
        run_compose(
            [
                "up", "-d", "--no-deps", "--force-recreate",
                "queue_service",
            ],
            env={"QUEUE_LATENCY_SECONDS": "0"},
        )
        wait_for_url(f"{QUEUE_URL}/")


def scenario_clinic_down(run_id, count=20):
    failed_samples, failed_statuses, failed_errors = [], [], []
    keys = [
        f"exp-clinic-down-{run_id}-{index}"
        for index in range(count)
    ]
    patients = [
        f"EXP-CD-{run_id}-{index}"
        for index in range(count)
    ]

    try:
        run_compose(["stop", "clinic_service"])
        time.sleep(1)

        queue_reads_while_down = measure_queue_reads(10)

        for patient_id, key in zip(patients, keys):
            elapsed_ms, response, error = book_turn(patient_id, key)
            if error is not None:
                failed_errors.append(error)
            else:
                failed_samples.append(elapsed_ms)
                failed_statuses.append(response.status_code)
    finally:
        run_compose(["start", "clinic_service"])
        wait_for_url(f"{CLINIC_URL}/", timeout=120)

    recovery_samples, recovery_statuses, recovery_errors = [], [], []
    recovery_payloads = []

    for patient_id, key in zip(patients, keys):
        elapsed_ms, response, error = book_turn(patient_id, key)
        if error is not None:
            recovery_errors.append(error)
        else:
            recovery_samples.append(elapsed_ms)
            recovery_statuses.append(response.status_code)
            if response.status_code == 201:
                recovery_payloads.append(response.json())

    replay_elapsed_ms, replay_response, replay_error = book_turn(
        patients[0],
        keys[0],
    )

    queue_response = client.get(
        f"{QUEUE_URL}/queues/{CLINIC_ID}",
        params={"booking_date": BOOKING_DATE},
    )
    patient_set = set(patients)
    created_for_patients = [
        item for item in queue_response.json()["queue"]
        if item["patient_id"] in patient_set
    ]
    turn_numbers = [item["turn_number"] for item in recovery_payloads]

    return {
        "while_clinic_down": {
            "bookings": summarize(
                failed_samples, failed_statuses, failed_errors
            ),
            "queue_reads": queue_reads_while_down,
        },
        "after_clinic_restart": {
            "bookings": summarize(
                recovery_samples, recovery_statuses, recovery_errors
            ),
            "unique_turn_numbers": len(set(turn_numbers)) == count,
            "turn_numbers_are_consecutive": (
                bool(turn_numbers)
                and sorted(turn_numbers) == list(
                    range(min(turn_numbers), min(turn_numbers) + count)
                )
            ),
            "bookings_visible_in_queue": len(created_for_patients),
        },
        "idempotent_replay": {
            "status_code": (
                replay_response.status_code
                if replay_response is not None
                else None
            ),
            "replayed_header": (
                replay_response.headers.get("Idempotent-Replayed")
                if replay_response is not None
                else None
            ),
            "same_booking_id": (
                replay_response is not None
                and recovery_payloads
                and replay_response.json().get("id")
                == recovery_payloads[0].get("id")
            ),
            "elapsed_ms": round(replay_elapsed_ms, 2),
            "error": replay_error,
        },
    }


def wait_for_notification(patient_id, timeout):
    deadline = time.time() + timeout
    last_count = 0

    while time.time() < deadline:
        response = client.get(
            f"{NOTIFICATION_URL}/notifications",
            params={"patient_id": patient_id},
        )
        if response.status_code == 200:
            body = response.json()
            last_count = body["count"]
            if body["count"] > 0:
                return body["notifications"][0]
        time.sleep(0.5)

    return None if last_count == 0 else {"pending": True}


def scenario_consumer_down(run_id, count=10):
    booking_samples, booking_statuses, booking_errors = [], [], []
    patients = [
        f"EXP-NC-{run_id}-{index}"
        for index in range(count)
    ]

    try:
        run_compose(["stop", "notification_consumer"])
        time.sleep(1)

        first_booking_time = None
        for index, patient_id in enumerate(patients):
            elapsed_ms, response, error = book_turn(
                patient_id,
                f"exp-consumer-down-{run_id}-{index}",
            )
            if index == 0:
                first_booking_time = time.perf_counter()
            if error is not None:
                booking_errors.append(error)
            else:
                booking_samples.append(elapsed_ms)
                booking_statuses.append(response.status_code)

        time.sleep(2)
        visible_while_stopped = wait_for_notification(
            patients[0], timeout=4
        )
    finally:
        run_compose(["start", "notification_consumer"])

    notification = wait_for_notification(patients[0], timeout=60)
    delay_ms = (
        (time.perf_counter() - first_booking_time) * 1000
        if first_booking_time is not None
        else None
    )

    return {
        "bookings_while_consumer_stopped": summarize(
            booking_samples, booking_statuses, booking_errors
        ),
        "notification_visible_while_consumer_stopped": (
            visible_while_stopped is not None
        ),
        "notification_after_restart": (
            {
                "event_type": notification.get("event_type"),
                "status": notification.get("status"),
                "channel": notification.get("channel"),
                "clinic_name": notification.get("clinic_name"),
                "turn_number": notification.get("turn_number"),
            }
            if notification is not None
            else None
        ),
        "delay_from_booking_to_notification_ms": (
            round(delay_ms, 2) if delay_ms is not None else None
        ),
    }


def main():
    parser = argparse.ArgumentParser(
        description="Run Field Clinic performance/failure experiments"
    )
    parser.add_argument(
        "--scenario",
        choices=["all", "normal", "latency", "clinic-down", "consumer-down"],
        default="all",
    )
    parser.add_argument("--requests", type=int, default=50)
    parser.add_argument("--output", default=str(DEFAULT_OUTPUT))
    args = parser.parse_args()

    run_id = uuid.uuid4().hex[:6].upper()
    results = {
        "run_id": run_id,
        "timestamp_utc": time.strftime(
            "%Y-%m-%dT%H:%M:%SZ", time.gmtime()
        ),
        "booking_date": BOOKING_DATE,
        "clinic_id": CLINIC_ID,
        "queue_read_requests": args.requests,
        "scenarios": {},
    }

    print(f"Experiment run {run_id} on {BOOKING_DATE}")
    print("Checking stack health...")
    wait_for_url(f"{CLINIC_URL}/")
    wait_for_url(f"{QUEUE_URL}/")
    wait_for_url(f"{NOTIFICATION_URL}/")
    ensure_experiment_clinic()

    selected = (
        ["normal", "latency", "clinic-down", "consumer-down"]
        if args.scenario == "all"
        else [args.scenario]
    )

    try:
        for scenario in selected:
            print(f"\nRunning scenario: {scenario}")
            if scenario == "normal":
                result = scenario_normal(run_id, args.requests)
            elif scenario == "latency":
                result = scenario_latency(run_id, args.requests)
            elif scenario == "clinic-down":
                result = scenario_clinic_down(run_id)
            else:
                result = scenario_consumer_down(run_id)

            results["scenarios"][scenario] = result
            print(json.dumps(result, indent=2))
    finally:
        client.close()

    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(results, indent=2),
        encoding="utf-8",
    )
    print(f"\nResults written to {output_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"Experiment failed: {error}", file=sys.stderr)
        sys.exit(1)
