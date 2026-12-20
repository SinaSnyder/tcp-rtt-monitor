# TCP RTT Monitor – Advanced Version

Computer Networks course project (term project, academic year 1405). Instructor: Dr. Mohammad Hosseini, Faculty of Computer Engineering.

## Project goal
Design and implement a system to measure and analyze Round Trip Time (RTT) in TCP connections. It consists of three main parts: a multi-threaded TCP server, a TCP client that sends concurrent PING requests, and a dashboard to view/analyze results.

## Requirements
- Python 3 (standard library only for networking).
- TCP socket programming.
- Files: `server.py`, `client.py`, `dashboard.py`, `results.csv`, `README.md`, `report.pdf`, `tests/`.

## How to run the server
```bash
python server.py --port 5000 --min-delay 10 --max-delay 100 --drop-rate 0.15
```
Options:
- `--port` : port to listen on (required)
- `--min-delay` : minimum artificial response delay in milliseconds
- `--max-delay` : maximum artificial response delay in milliseconds
- `--drop-rate` : probability of dropping a response (0..1), simulated at application layer

## How to run the client
```bash
python client.py c1 100 --window 4 --max-retx 3
```
Options:
- `client_id` : client identifier (string without spaces)
- `total_pings` : number of PING requests (minimum 20 enforced)
- `--host` : server host (default 127.0.0.1)
- `--port` : server port (default 5000)
- `--window` : window size (max concurrent unacknowledged requests)
- `--max-retx` : max retransmissions per request

Multiple clients can run concurrently:
```bash
python client.py c1 100 --window 4 &
python client.py c2 100 --window 10 &
python client.py c3 100 --window 1 &
```

## How client_id is determined
Passed as the first positional argument to `client.py`. It must contain no spaces. The server echoes it in `WELCOME <client_id> <session_id>` and stores it in `results.csv`.

## How the number of requests is determined
Passed as the second positional argument (`total_pings`). The project requires at least 20 requests per run; the client enforces `max(N, 20)`.

## How Window Size is set
Via `--window`. It bounds the number of requests awaiting ACK at any time. When an ACK returns, a slot frees and a new request is sent (if any remain).

## How retransmission count is set
Via `--max-retx`. Maximum retransmissions per request. On timeout, the request is retransmitted with `attempt` incremented and `TimeoutInterval` doubled (exponential backoff). If all attempts fail, the request is marked lost.

## How delay and drop rate are set
Server-side simulation:
- `--min-delay` / `--max-delay` : random uniform delay added before each PONG (ms).
- `--drop-rate` : probability a PONG is dropped (simulated application-layer loss).

## How to run the dashboard
```bash
python dashboard.py
```
Reads `results.csv` and shows a table, average-RTT and packet-loss bar charts, summary counts, sorting, client_id filtering, and auto-refresh (re-reads CSV every 3 seconds).

## RTT algorithm (summary)
- `SampleRTT` = receive time − send time of a successful transmission.
- `EstimatedRTT = (1−α)·EstimatedRTT + α·SampleRTT`, α = 0.125.
- `DevRTT = (1−β)·DevRTT + β·|SampleRTT − EstimatedRTT|`, β = 0.25.
- `TimeoutInterval = EstimatedRTT + 4·DevRTT`.
- First valid sample: `EstimatedRTT = SampleRTT`, `DevRTT = SampleRTT/2`.
- Initial `TimeoutInterval` = 1000 ms before the first sample.
- Karn's algorithm: `SampleRTT` of retransmitted requests is not used to update EstimatedRTT/DevRTT nor counted as a valid RTT sample.
- Jitter = mean absolute difference of consecutive valid RTT samples sorted by sequence_number (null if < 2 samples).
- `packet_loss_rate = (lost_pings / total_pings) * 100`.

## Error codes (server -> client)
`ERROR <code>`:
- 100: Invalid message format
- 101: Message received before HELLO / unexpected message
- 102: Invalid JSON in STATS
- 103: Missing required fields in STATS

## results.csv
The server appends one row per completed session (thread-safe). Header:
`client_id,session_id,total_pings,successful_pings,lost_pings,total_attempts,retransmissions,packet_loss_rate,valid_rtt_samples,avg_rtt_ms,min_rtt_ms,max_rtt_ms,jitter_ms,estimated_rtt_ms,dev_rtt_ms,timeout_ms`

## Tests
Run automatic tests:
```bash
python -m unittest discover -s tests -v
```

## Deliverable
Zip the project as: `HW1 - [Full Name] - [Student ID].zip` containing source code, README, final report, and sample results.
