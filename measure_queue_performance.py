import time
import statistics
import httpx


URL = (
    "http://localhost:8001/queues/"
    "CONCURRENT_TEST_CLINIC"
    "?booking_date=2026-12-26"
)

TOTAL_REQUESTS = 50


def percentile(values, percent):
    sorted_values = sorted(values)
    index = round((percent / 100) * (len(sorted_values) - 1))
    return sorted_values[index]


def main():
    response_times = []
    successful = 0
    failed = 0

    print("Starting Queue Service performance test...")
    print(f"Total requests: {TOTAL_REQUESTS}")

    with httpx.Client(timeout=10.0) as client:

        for i in range(TOTAL_REQUESTS):
            start = time.perf_counter()

            try:
                response = client.get(URL)

                elapsed = (
                    time.perf_counter() - start
                ) * 1000

                if response.status_code == 200:
                    successful += 1
                    response_times.append(elapsed)
                else:
                    failed += 1

                print(
                    f"Request {i + 1}: "
                    f"HTTP {response.status_code}, "
                    f"{elapsed:.2f} ms"
                )

            except httpx.RequestError as error:
                failed += 1
                print(f"Request {i + 1}: Failed - {error}")

    print("\n========== PERFORMANCE RESULTS ==========")
    print(f"Total requests: {TOTAL_REQUESTS}")
    print(f"Successful requests: {successful}")
    print(f"Failed requests: {failed}")

    if response_times:
        print(
            f"Average response time: "
            f"{statistics.mean(response_times):.2f} ms"
        )

        print(
            f"P50 response time: "
            f"{percentile(response_times, 50):.2f} ms"
        )

        print(
            f"P95 response time: "
            f"{percentile(response_times, 95):.2f} ms"
        )

    print("==========================================")


if __name__ == "__main__":
    main()