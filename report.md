# Final Project Report – TCP RTT Monitor (Advanced Version)

## 1. Architecture
The system consists of three main components implemented in Python using standard TCP sockets:

1. **server.py** — Multi-threaded TCP server. Listens on a configured port, spawns a daemon thread per client connection, performs the `HELLO`/`WELCOME` handshake with a unique `session_id`, handles `HELLO`, `PING`, and `STATS`, simulates delay and drop rate, sends `PONG` responses concurrently (allowing out-of-order arrival), validates `STATS` (including `session_id`/`client_id` matching and duplicate-session protection), and appends rows to `results.csv` under thread-safe locks.
2. **client.py** — Window-based TCP client. Performs handshake, sends `N` `PING` requests (`N >= 20`) up to `--window` outstanding requests, records send times per attempt, matches `PONG` by `(sequence_number, attempt)`, updates `EstimatedRTT`/`DevRTT`/`TimeoutInterval` using Karn's algorithm, retransmits with exponential backoff up to `--max-retx`, ignores late/duplicate responses, and sends single-line JSON `STATS` before closing after `STATS_OK`.
3. **dashboard.py** — Tkinter GUI reading `results.csv`. Displays all client rows in a scrollable table, bar charts for average RTT and packet-loss rate, column sorting (preserved across auto-refresh), `client_id` filtering, summary counts, average jitter, and periodic auto-refresh.

## 2. Behavior of EstimatedRTT, DevRTT, and TimeoutInterval
- `EstimatedRTT` tracks the exponentially weighted moving average of valid (first-attempt) `SampleRTT` values (`alpha = 0.125`).
- `DevRTT` captures RTT variation (`beta = 0.25`) and widens under high delay spread.
- `TimeoutInterval = EstimatedRTT + 4 * DevRTT` adapts dynamically after the first valid sample (starting at `1000 ms`).

## 3. Comparison Across Window Sizes (`--window 1` vs `--window 10`)
- `--window 1` (stop-and-wait): lower concurrency, typically longer total run time, and fewer simultaneous in-flight timeouts.
- `--window 10` (pipelined): higher throughput and shorter total completion time on stable links, at the cost of more concurrent outstanding requests when loss occurs.

## 4. Effect of Artificial Delay Increase
Raising `--min-delay` and `--max-delay` increases `SampleRTT`, shifting `EstimatedRTT` and `TimeoutInterval` upward. Under 800–1500 ms delays, requests exceeding the current timeout trigger retransmissions; responses arriving after final failure are ignored without double counting.

## 5. Effect of Drop Rate
At `--drop-rate 0.30`, roughly 30% of responses are dropped at the application layer, increasing `retransmissions` and `total_attempts`. Requests that exhaust `--max-retx` increment `lost_pings` and raise `packet_loss_rate = (lost_pings / total_pings) * 100`.

## 6. Out-of-Order Response Handling
Because each `PING` is processed in a responder thread with independent random sleep, `PONG` frames can arrive out of sequence order. The client keys responses by `(sequence_number, attempt)` rather than assuming FIFO arrival, and discards duplicate or post-completion responses.

## 7. Behavior on Client Disconnection
When a client disconnects abruptly, `recv` returns empty or raises `OSError`, the server marks the handler inactive, closes the socket, and continues serving other clients. If disconnection happens before a valid `STATS` message is persisted, no CSV row is written.

## 8. Sample Results & Test Scenarios
Sample persisted rows in `results.csv`:

| client_id | session_id | total_pings | successful_pings | lost_pings | total_attempts | retransmissions | packet_loss_rate | valid_rtt_samples | avg_rtt_ms | min_rtt_ms | max_rtt_ms | jitter_ms | estimated_rtt_ms | dev_rtt_ms | timeout_ms |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| c1 | d0b4f484-2851-4cc5-b529-a0db38e77772 | 20 | 20 | 0 | 23 | 3 | 0.0 | 17 | 34.5292 | 8.0328 | 77.24 | 22.2706 | 38.2523 | 22.0279 | 126.364 |
| c2 | ce4e2705-e1ed-4fe4-b661-e6a85a2f8269 | 20 | 20 | 0 | 22 | 2 | 0.0 | 18 | 26.191 | 5.9452 | 49.9575 | 16.2936 | 29.9464 | 11.4558 | 75.7695 |

Executed test checklist:
1. Concurrency (5+ simultaneous clients): verified thread safety and CSV isolation.
2. Window size (`1` vs `10`): compared mean RTT, completion time, and retransmissions.
3. Elevated delay (`10–200 ms`): verified RTT and timeout adaptation.
4. Packet loss (`0.30`): verified retransmissions and loss-rate calculation.
5. Timeout / late responses (`800–1500 ms`): verified backoff and duplicate/late filtering.
6. Sudden disconnect: verified server stability and no partial CSV entry.
7. Invalid messages: verified `ERROR` codes (`100`–`105`).

> Note: Export this report to `report.pdf` and attach dashboard screenshots from your live runs before building `[Full Name] [Student ID].zip`.