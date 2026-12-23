# TCP RTT Monitor – Advanced Version

Computer Networks course project (term project, academic year 1405). Instructor: Dr. Mohammad Hosseini, Faculty of Computer Engineering.

## Project goal
Design and implement a system to measure and analyze Round Trip Time (RTT) in TCP connections. It consists of three main parts:
- A multi-threaded TCP server (`server.py`)
- A TCP client (`client.py`) that sends concurrent `PING` requests using Window-Based Transmission
- A dashboard (`dashboard.py`) to view and analyze client results

## Requirements
- Python 3 (standard library only for networking and GUI).
- TCP socket programming.
- Mandatory files/folders: `server.py`, `client.py`, `dashboard.py`, `results.csv`, `README.md`, `report.pdf`, `tests/`.

## How to run the server
```bash
python server.py --port 5000 --min-delay 10 --max-delay 100 --drop-rate 0.15
```
Options:
- `--port`: port to listen on (required)
- `--min-delay`: minimum artificial response delay in milliseconds (`>= 0`)
- `--max-delay`: maximum artificial response delay in milliseconds (`>= min-delay`)
- `--drop-rate`: probability of dropping a response (`0.0..1.0`), simulated at the application layer

## How to run the client
```bash
python client.py c1 100 --window 4 --max-retx 3
```
Arguments & options:
- `client_id`: client identifier (string without spaces). Echoed in `WELCOME <client_id> <session_id>` and stored in `results.csv`.
- `total_pings`: number of `PING` requests (minimum `20` enforced; values below `20` emit a warning and clamp to `20`).
- `--host`: server host (default `127.0.0.1`)
- `--port`: server port (default `5000`)
- `--window`: window size (maximum concurrent unacknowledged requests)
- `--max-retx`: maximum retransmissions per request

Multiple clients can run concurrently (Linux/macOS):
```bash
python client.py c1 100 --window 4 &
python client.py c2 100 --window 10 &
python client.py c3 100 --window 1 &
```

Concurrent execution on Windows (PowerShell):
```powershell
1..5 | ForEach-Object {
    $id = "c$_"
    $win = @(4,1,10,4,6)[$_ - 1]
    Start-Process python `
        -ArgumentList "client.py $id 25 --window $win --max-retx 3" `
        -NoNewWindow -PassThru
} | Wait-Process
```

## How delay and drop rate are set
Server-side simulation:
- `--min-delay` / `--max-delay`: random uniform delay added before each `PONG` (ms).
- `--drop-rate`: probability that a `PONG` is artificially dropped (not real TCP packet loss).

## How to run the dashboard
```bash
python dashboard.py
```
Reads `results.csv` and provides:
- Table of all clients with horizontal/vertical scrollbars
- Bar charts comparing average RTT and packet-loss rate across clients
- Sorting by any column (default: `avg_rtt_ms` descending; preserved across refreshes)
- Filtering by `client_id` (with `Clear` button)
- Summary counts (clients, successful pings, lost pings, retransmissions, average jitter)
- Automatic refresh every 3 seconds without restarting

## RTT algorithm (summary)
- `SampleRTT = receive_time - send_time` of a successful transmission.
- `EstimatedRTT = (1 - alpha) * EstimatedRTT + alpha * SampleRTT`, where `alpha = 0.125`.
- `DevRTT = (1 - beta) * DevRTT + beta * |SampleRTT - EstimatedRTT|`, where `beta = 0.25`.
- `TimeoutInterval = EstimatedRTT + 4 * DevRTT`.
- First valid sample: `EstimatedRTT = SampleRTT`, `DevRTT = SampleRTT / 2`.
- Initial `TimeoutInterval`: `1000 ms` before the first valid sample.
- **Karn's algorithm**: `SampleRTT` from retransmitted requests is excluded from updating `EstimatedRTT`/`DevRTT` and is not counted in `valid_rtt_samples`.
- **Timeout backoff**: on timeout, `TimeoutInterval` doubles; after a backoff, it is recomputed from the formula once the first valid `SampleRTT` arrives.
- **Jitter**: mean absolute difference of consecutive valid RTT samples sorted by `sequence_number` (`null` if fewer than 2 valid samples).
- **Packet loss rate**: `(lost_pings / total_pings) * 100`.

## Protocol & STATS flow
- Handshake: `HELLO <client_id>\n` -> `WELCOME <client_id> <session_id>\n`
- Ping-Pong: `PING <sequence_number> <attempt>\n` -> `PONG <sequence_number> <attempt>\n`
- Final stats: single-line `STATS <json>\n` -> `STATS_OK <session_id>\n`

## Error codes (server -> client)
`ERROR <code>`:
- `100`: Invalid message format
- `101`: Message received before `HELLO` / unexpected message
- `102`: Invalid JSON in `STATS`
- `103`: Missing required fields in `STATS`
- `104`: Invalid `STATS` values or `client_id` / `session_id` mismatch
- `105`: Duplicate `STATS` submission for the same session

## results.csv
The server appends one row per completed session (thread-safe and deduplicated by `session_id`). Header:
`client_id,session_id,total_pings,successful_pings,lost_pings,total_attempts,retransmissions,packet_loss_rate,valid_rtt_samples,avg_rtt_ms,min_rtt_ms,max_rtt_ms,jitter_ms,estimated_rtt_ms,dev_rtt_ms,timeout_ms`

## Required test scenarios
1. Concurrent execution of at least 5 clients
2. Window size comparison (`--window 1` vs `--window 10`)
3. Elevated delay (`--min-delay 10 --max-delay 200`)
4. Packet loss (`--drop-rate 0.30`)
5. Timeout behavior with late responses (e.g., 800–1500 ms)
6. Sudden client disconnection
7. Invalid messages and `ERROR` responses

## Tests
Run automatic tests:
```bash
python -m unittest discover -s tests -v
```
