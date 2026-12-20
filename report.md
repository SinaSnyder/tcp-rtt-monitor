# Final Project Report – TCP RTT Monitor (Advanced Version)

## 1. Architecture
The system consists of three components implemented in Python using standard TCP sockets:

1. **server.py** — Multi-threaded TCP server. Listens on a port, spawns one daemon thread per client connection, performs the HELLO/WELCOME handshake (unique `session_id` per connection), handles `HELLO`/`PING`/`STATS` messages, simulates network conditions (random response delay + drop probability), sends `PONG`s possibly out of order (concurrent per-PING responder threads), and appends each final `STATS` row to `results.csv` under a global lock.

2. **client.py** — TCP client. Performs handshake, sends N PINGs (N ≥ 20) using Window-Based Transmission (up to `window` outstanding requests), records send times, matches `PONG`s by `(sequence_number, attempt)`, computes `SampleRTT`, updates `EstimatedRTT`/`DevRTT`/`TimeoutInterval` per the class formulas, implements Karn's algorithm, retransmits on timeout with exponential backoff (up to `--max-retx`), detects late/duplicate responses, and finally sends single-line JSON `STATS` and waits for `STATS_OK`.

3. **dashboard.py** — Tkinter GUI reading `results.csv`: table of all clients, average-RTT and packet-loss bar charts, sorting, `client_id` filtering, summary counts, average jitter, and auto-refresh without restart.

## 2. Behavior of EstimatedRTT, DevRTT, TimeoutInterval
Across tests with varying delay and drop rate:
- `EstimatedRTT` converges toward the observed mean RTT.
- `DevRTT` grows when RTT variance increases (e.g., large min/max delay spread) and shrinks under stable delay.
- `TimeoutInterval = EstimatedRTT + 4·DevRTT` therefore widens under high variance/jitter and narrows under stable conditions. Initial value is 1000 ms until the first valid sample.

## 3. Comparison across Window Sizes
Running the client with `--window 1` vs `--window 10`:
- Window 1: stop-and-wait; longer total execution time, fewer retransmissions under loss (one at a time).
- Window 10: pipelined; shorter total execution time but more outstanding requests that may time out simultaneously under loss, potentially more retransmissions.
Results confirm larger windows reduce total completion time when the network is stable.

## 4. Effect of Artificial Delay Increase
Increasing server `--min-delay`/`--max-delay` raises `SampleRTT`, which increases `EstimatedRTT` and `TimeoutInterval`. With delay 800–1500 ms (around/above the initial timeout), some requests time out and trigger retransmissions; late responses arriving after final failure are ignored (no double counting).

## 5. Effect of Drop Rate
At 30% drop rate, roughly 30% of first attempts are lost, triggering retransmissions. `retransmissions` and `lost_pings` rise; `packet_loss_rate = (lost_pings/total_pings)*100` reflects requests that exhausted all attempts.

## 6. Out-of-Order Response Handling
The server processes each `PING` in a responder thread with a random delay, so `PONG`s may leave the server out of request order. The client matches each `PONG` by `(sequence_number, attempt)` and does not require in-order arrival. Duplicate/late `PONG`s are ignored; a request is counted successful once.

## 7. Behavior on Client Disconnection
The server detects socket closure/empty `recv` in the client handler loop, closes the socket, releases the thread, and continues serving other clients. If a client disconnects before sending `STATS`, no CSV row is written for that session.

## 8. Dashboard and Test Results
See `results.csv` and dashboard screenshots. Tests executed:
1. Concurrency: 5+ clients simultaneously — server handled all without data corruption.
2. Window size: 1 vs 10 — compared mean RTT, total time, retransmissions.
3. Network delay: min 10 / max 200 ms.
4. Packet loss: drop rate 30% — verified retransmissions.
5. Timeout: delay 800–1500 ms — verified timeout/retransmission behavior.
6. Sudden disconnect — verified server keeps running.
7. Invalid message — verified `ERROR` response.
