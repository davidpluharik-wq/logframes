# logframes

[![CI](https://github.com/davidpluharik-wq/logframes/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/davidpluharik-wq/logframes/actions/workflows/ci.yml)

Groups journald JSON, nginx access/error and JSON-line logs into deterministic
incident frames using fixed-window error counts. It reads files (or stdin),
writes nothing, makes no network calls and has no runtime dependencies.

## Purpose

`logframes` answers one question about a pile of logs: when did errors come in
bursts, which services were involved, and what did the repeated messages look
like? It aligns events to fixed windows, marks windows whose error count reaches
a threshold, merges neighbouring hot windows into frames and summarizes each
frame with counts, services and normalized message signatures.

The output is deterministic: the same input and options always produce the same
text and JSON. There is no machine learning, no sampling and no scoring model to
tune.

## Problem

Finding an incident in plain logs usually means grepping for `error`, eyeballing
timestamps and losing track of which services were noisy at the same time. Log
shipping stacks solve this with servers and storage, which is heavy when all you
have is a directory of rotated files on a host or a CI artifact.

## Features

- **Three log families**: systemd-journald JSON exports, nginx access/error
  logs, and line-delimited application JSON.
- **Auto or explicit format**: detect per line by default, or force one parser
  with `--format`. Unknown and malformed lines become counted parse issues with
  file, line, code and message; they never abort the run.
- **Fixed-window burst detection**: `--window SECONDS` aligns windows to epoch
  multiples, `--threshold N` marks a window hot when it contains at least `N`
  error events, and `--gap SECONDS` allows quiet seconds between hot windows
  that belong to the same frame.
- **Incident frames**: each frame has id, start, end, duration, hot window
  count, event/error/warning/info counts, peak error count in a hot window, a
  baseline median across active windows, a burst factor, ranked services and
  ranked message signatures.
- **Deterministic message signatures**: UUIDs, IPv4 addresses, quoted strings,
  hex values and numbers are replaced with `<uuid>`, `<ip>`, `<str>`, `<hex>` and
  `<n>` so repeated messages group identically on every run.
- **Three commands**: `frames` prints full frame reports, `check` prints one
  line per frame and exits 1 when any frame exists, `stats` prints totals, time
  range, services, signatures and window counts.
- **Text and JSON**: aligned human-readable text, or one JSON object with a
  stable key order. `--json` works before or after the subcommand.
- **Time filtering**: `--since` (inclusive) and `--until` (exclusive) accept
  ISO 8601 timestamps or Unix epoch seconds.
- Python 3.9+, zero third-party packages, MIT licensed.

## How it works

1. Every input file is read as UTF-8 (or standard input for `-`). Blank lines
   are skipped. Each remaining line goes to the auto detector or the chosen
   `--format` parser and becomes either an event or a parse issue.
2. Events are filtered by `--since`/`--until` and sorted by `(timestamp,
   source, line)`. Each event's message is normalized into a signature.
3. Every event is assigned to a fixed window: `floor(timestamp / window) *
   window`, so windows are aligned to Unix epoch multiples, not to the first
   event in the file.
4. A window is hot when its error count is at least `--threshold` (warnings and
   info events never make a window hot). Consecutive hot windows are merged when
   the quiet time between the end of one and the start of the next is at most
   `--gap` seconds; merged runs form frames.
5. A frame spans from the first hot window's start to the last hot window's
   end. Its event counts cover every event in that range, including warnings
   and info events and any quiet windows skipped by a non-zero `--gap`.
6. The baseline median is the median error count across windows that contain at
   least one event (quiet windows with no events are not counted). A frame's
   burst factor is its peak hot-window error count divided by
   `max(1, baseline_median)`; it is rounded to two decimals.
7. Text and JSON are two views over the same analysis object, so their counts
   always agree. Nothing is written, no subprocess is started and no socket is
   opened.

## Requirements

- Python 3.9 or newer (CI runs 3.9, 3.11, 3.13 and 3.14); no third-party
  packages are needed at runtime.
- Inputs are UTF-8 text files or standard input.

## Installation

From a checkout:

```sh
python -m pip install .
```

For development, install in editable mode with `python -m pip install -e .`.
Either way the console script is `logframes`, and `python -m logframes` works
without installing.

## Input formats

| Kind | Recognized fields | Where it comes from |
| --- | --- | --- |
| json (journald) | JSON object with `__REALTIME_TIMESTAMP` (microseconds since the epoch) or `PRIORITY` and `MESSAGE` | systemd-journald export |
| json (application) | JSON object with `ts`/`time`/`timestamp`, `message`/`msg`/`text`, optional `level`/`severity`/`lvl` and `service`/`app`/`logger`/`component`/`subsystem` | Line-delimited application logs |
| nginx-access | Combined or common access entry (`$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent`) | nginx `access.log` |
| nginx-error | Clock, `[level]`, PID#TID and message | nginx `error.log` |

Journald `MESSAGE` may be a string or a JSON byte array (decoded as UTF-8 with
replacement characters). Application JSON timestamps may be ISO 8601 strings or
numeric epoch seconds. HTTP status 4xx maps to `warning`, 5xx maps to `error`
and everything else to `info`; nginx error levels map emerg/alert/crit/error to
`error`, warn to `warning`, and notice/info/debug to `info`. Journald priority
0–3 is `error`, 4 is `warning` and 5–7 is `info`. JSON levels such as `fatal`,
`err`, `warn` and `debug` are mapped to those same three levels.

## Quick start

The repository ships with generated examples under `examples/`. Three files
mixed together produce two incident frames and exit 0:

```console
$ logframes frames examples/access.log examples/app.jsonl examples/journal.jsonl
3 files: 41 events (21 errors, 4 warnings, 16 info), 0 malformed
window 60s, threshold 3 errors, gap 0s; baseline median 0 errors/window

2 frames

frame-1  2026-01-15T10:01:00Z .. 2026-01-15T10:03:00Z  (120s, 2 hot windows)
  events 17: 14 errors, 3 warnings; 0 info; peak 7 errors/window; burst factor 7.00x
  services: nginx 7, api 3, nginx.service 3, postgresql.service 2, worker 2
  signatures:
    6  get /api/orders/<n> -> <n>
    2  connect() failed (<n>: connection refused) while connecting to upstream
    2  database timeout after <n>ms
    2  fatal: remaining connection slots are reserved for non-replication superuser ...
    2  job <n> failed: database timeout after <n>ms

frame-2  2026-01-15T10:20:00Z .. 2026-01-15T10:21:00Z  (60s, 1 hot window)
  events 7: 6 errors, 1 warning; 0 info; peak 6 errors/window; burst factor 6.00x
  services: api 3, nginx 3, nginx.service 1
  signatures:
    3  get /api/orders/<n> -> <n>
    2  upstream connect failed after <n>ms
    1  retrying order <n> attempt <n>
    1  upstream timed out (<n>: connection timed out) while reading response header
```

`check` prints one compact line per frame and exits 1 when any frame is
reported:

```console
$ logframes check examples/access.log examples/app.jsonl examples/journal.jsonl
frame-1 2026-01-15T10:01:00Z..2026-01-15T10:03:00Z: 14 errors in 2 hot windows (peak 7, burst 7.00x)
frame-2 2026-01-15T10:20:00Z..2026-01-15T10:21:00Z: 6 errors in 1 hot window (peak 6, burst 6.00x)
2 frames: 20 errors in 3 hot windows
```

`stats` summarizes events, the time range, services, signatures and windows:

```console
$ logframes stats examples/access.log examples/app.jsonl examples/journal.jsonl
3 files: 41 events (21 errors, 4 warnings, 16 info), 0 malformed
window 60s, threshold 3 errors, gap 0s; baseline median 0 errors/window
range: 2026-01-15T10:00:02Z .. 2026-01-15T10:20:40Z
windows: 10 active, 3 hot; frames: 2
services:
  nginx               19
  api                 9
  nginx.service       4
  worker              3
  cron.service        2
  postgresql.service  2
  sshd.service        1
  systemd.service     1
top signatures:
  12  get /api/orders/<n> -> <n>
  5  get /health -> <n>
  2  connect() failed (<n>: connection refused) while connecting to upstream
  2  database timeout after <n>ms
  2  fatal: remaining connection slots are reserved for non-replication superuser ...
```

A quiet log has no frames and `check` exits 0:

```console
$ logframes check examples/clean.jsonl
no frames
```

```console
$ logframes stats examples/clean.jsonl
1 file: 4 events (0 errors, 0 warnings, 4 info), 0 malformed
window 60s, threshold 3 errors, gap 0s; baseline median 0 errors/window
range: 2026-01-15T10:10:00Z .. 2026-01-15T10:11:30Z
windows: 2 active, 0 hot; frames: 0
services:
  api     3
  worker  1
top signatures:
  1  queue drained
  1  request completed in <n>ms
  1  server started on port <n>
  1  shutdown requested
```

Malformed lines are reported as issues without stopping the analysis; `frames`
still exits 0:

```console
$ logframes frames examples/broken.log
1 file: 1 event (0 errors, 0 warnings, 1 info), 2 malformed
window 60s, threshold 3 errors, gap 0s; baseline median 0 errors/window

no frames

malformed lines:
  examples/broken.log:2: invalid-json: invalid JSON: Expecting property name enclosed in double quot...
  examples/broken.log:3: unrecognized-line: line does not match any supported log format
```

Note that the `check` block for the example logs shows output from a command
that exits 1; that is the expected status when any frame is reported. Parse
issues do not affect the exit code.

## CLI reference

```
logframes [--version] [--json] COMMAND ...
```

| Command | Usage | Purpose |
| --- | --- | --- |
| `frames` | `logframes frames [options] FILE...` | full report for each incident frame; exits 0 |
| `check` | `logframes check [options] FILE...` | one line per frame; exits 1 when any frame exists |
| `stats` | `logframes stats [options] FILE...` | event, range, service, signature and window summary; exits 0 |

Options accepted by every command:

- `--json` emits JSON instead of text; accepted before or after the subcommand.
- `--format {auto,journald,nginx-access,nginx-error,json}` selects the parser.
  The default `auto` decides per line.
- `--window SECONDS` sets the fixed window size (positive integer, default 60).
- `--threshold N` sets the number of errors a window needs to be hot (positive
  integer, default 3).
- `--gap SECONDS` allows quiet seconds between hot windows of the same frame
  (non-negative integer, default 0).
- `--top N` limits how many message signatures each frame and the `stats`
  command show (positive integer, default 5).
- `--since TS` includes events at or after TS (default: no lower bound).
- `--until TS` includes events before TS (default: no upper bound).
- `--version` prints `logframes 0.1.0`.

`FILE` may be repeated and may be `-` for standard input. `--since` must be
earlier than `--until` when both are given.

Exit codes:

- `0` clean `check`, or a completed `frames`/`stats` run
- `1` `check` found at least one frame
- `2` usage error, unreadable input, invalid UTF-8, invalid `--since`/`--until`
  or invalid option values

Errors go to stderr as `logframes: <message>` and nothing is written to stdout
when the exit code is 2.

### Parse issue codes

| Code | Meaning |
| --- | --- |
| `invalid-json` | A line selected by the JSON, journald or auto (`{` prefix) parser is not valid JSON. |
| `missing-field` | A JSON object has no timestamp field or no message field. |
| `invalid-timestamp` | A timestamp is unparseable, malformed for its format or outside the supported range. |
| `invalid-priority` | A journald `PRIORITY` is not an integer from 0 through 7. |
| `invalid-field` | A field has the wrong type or value, an nginx level is unknown, an HTTP status is outside 100–599, or a JSON value is not an object. |
| `unrecognized-line` | A non-blank line does not match any supported format (auto) or the selected `--format`. |

Unrecognized lines and invalid entries are listed under `malformed lines:` in
text output and under `issues` in JSON; they never change the exit code.

## JSON output

With `--json`, all three commands emit one object with keys in this order:
`ok`, `files`, `format`, `window`, `threshold`, `gap`, `top`, `since`, `until`,
`total_events`, `errors`, `warnings`, `info`, `malformed`, `baseline_median`,
`frames`, `issues`. `ok` is true when no incident frames were detected (the same
condition `check` exits 0 on).

- `frames` and `check` then continue with `frames` and `issues`.
- `stats` instead continues with `first_ts`, `last_ts`, `active_windows`,
  `hot_windows`, `baseline_median`, `frame_count`, `services`, `signatures` and
  `issues`.

Each frame has `id`, `start`, `end`, `duration_seconds`, `windows`, `events`,
`errors`, `warnings`, `info`, `peak_window_errors`, `baseline_median`,
`burst_factor`, `services` (`service`, `count`) and `signatures` (`signature`,
`count`). Each issue has `file`, `line`, `code` and `message`. Timestamps are
UTC ISO 8601 strings.

This is the complete JSON output of `logframes --json check examples/access.log
examples/app.jsonl examples/journal.jsonl` (exit code 1):

```json
{
  "ok": false,
  "files": [
    "examples/access.log",
    "examples/app.jsonl",
    "examples/journal.jsonl"
  ],
  "format": "auto",
  "window": 60,
  "threshold": 3,
  "gap": 0,
  "top": 5,
  "since": null,
  "until": null,
  "total_events": 41,
  "errors": 21,
  "warnings": 4,
  "info": 16,
  "malformed": 0,
  "baseline_median": 0.0,
  "frames": [
    {
      "id": "frame-1",
      "start": "2026-01-15T10:01:00Z",
      "end": "2026-01-15T10:03:00Z",
      "duration_seconds": 120,
      "windows": 2,
      "events": 17,
      "errors": 14,
      "warnings": 3,
      "info": 0,
      "peak_window_errors": 7,
      "baseline_median": 0.0,
      "burst_factor": 7.0,
      "services": [
        {
          "service": "nginx",
          "count": 7
        },
        {
          "service": "api",
          "count": 3
        },
        {
          "service": "nginx.service",
          "count": 3
        },
        {
          "service": "postgresql.service",
          "count": 2
        },
        {
          "service": "worker",
          "count": 2
        }
      ],
      "signatures": [
        {
          "signature": "get /api/orders/<n> -> <n>",
          "count": 6
        },
        {
          "signature": "connect() failed (<n>: connection refused) while connecting to upstream",
          "count": 2
        },
        {
          "signature": "database timeout after <n>ms",
          "count": 2
        },
        {
          "signature": "fatal: remaining connection slots are reserved for non-replication superuser ...",
          "count": 2
        },
        {
          "signature": "job <n> failed: database timeout after <n>ms",
          "count": 2
        }
      ]
    },
    {
      "id": "frame-2",
      "start": "2026-01-15T10:20:00Z",
      "end": "2026-01-15T10:21:00Z",
      "duration_seconds": 60,
      "windows": 1,
      "events": 7,
      "errors": 6,
      "warnings": 1,
      "info": 0,
      "peak_window_errors": 6,
      "baseline_median": 0.0,
      "burst_factor": 6.0,
      "services": [
        {
          "service": "api",
          "count": 3
        },
        {
          "service": "nginx",
          "count": 3
        },
        {
          "service": "nginx.service",
          "count": 1
        }
      ],
      "signatures": [
        {
          "signature": "get /api/orders/<n> -> <n>",
          "count": 3
        },
        {
          "signature": "upstream connect failed after <n>ms",
          "count": 2
        },
        {
          "signature": "retrying order <n> attempt <n>",
          "count": 1
        },
        {
          "signature": "upstream timed out (<n>: connection timed out) while reading response header",
          "count": 1
        }
      ]
    }
  ],
  "issues": []
}
```

## Configuration

There are no configuration files, environment variables or saved state. All
input comes from arguments:

- `FILE...` are read-only UTF-8 text files, or `-` for standard input.
- Options apply to the whole run; there is no per-file option.
- With `--format auto`, a line is tried as JSON when it starts with `{` (then
  journald if it has `__REALTIME_TIMESTAMP` or journald markers, otherwise the
  application JSON schema), as an nginx error line when it starts with a
  `YYYY/MM/DD HH:MM:SS [level] PID#TID:` prefix, and as an nginx access line
  otherwise.

## Security notes

- `logframes` is read-only and offline. It opens only the input files (or
  reads standard input), writes nothing, starts no subprocess and opens no
  sockets.
- `logframes` never executes or evaluates log content.
- Output and JSON include messages, service names and file paths from the
  inputs; treat reports with the same care as the logs themselves.
- There is no size cap or streaming mode: each input file is read into memory
  and processed as a whole, so very large logs need `--since`/`--until` or
  pre-filtering.

## Limitations

- Burst detection is a documented heuristic based on error counts per fixed
  window. Warning and info events never mark a window hot, though they are
  counted inside frames and in totals.
- Windows are aligned to Unix epoch multiples, so the first and last windows
  may be partially covered by the input time range.
- The baseline median counts only windows that contain at least one event.
  Sparse logs therefore have a median of 0 and burst factors calculated as
  `peak / 1`.
- Signatures replace variable tokens with simple placeholders; messages that
  differ in wording stay separate, and the truncation at 80 characters can make
  two distinct long messages share a signature.
- Only the documented journald fields, combined/common nginx access lines,
  nginx error lines and JSON-line schemas are parsed. Multi-line messages and
  structured nginx formats are not reassembled or parsed.
- Nginx error timestamps carry no year or zone; they are interpreted in UTC
  from the clock as written.
- No live tailing, rotation handling, compression support or streaming; pass
  plain UTF-8 files or pipe through another tool.
- Not affiliated with or endorsed by systemd, journald or nginx.

## Development

Run the checks from the repository root:

```sh
python3 -m unittest discover -s tests -t .
python3 tools/make_demo.py --check
python3 scripts/check_readme.py
ruff check .
ruff format --check .
```

`tools/make_demo.py` is the single source of truth for the five example files
under `examples/`; `--check` fails if they differ. `scripts/check_readme.py`
reruns every command shown in the Quick start and compares the output line by
line. The test suite also includes a Python 3.9 grammar and standard-library
guard, since only 3.14 runs locally; the CI matrix runs the suite on 3.9, 3.11,
3.13 and 3.14. The checked-in test suite has 208 tests.

## License

MIT © 2026 David Pluhařík. See [LICENSE](LICENSE).
