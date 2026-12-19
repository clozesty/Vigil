# Vigil

A tiny, dependency-free logging library for Python.

Vigil builds log records from levels and timestamps, then fans them out to
attached **writers**. Each writer decides where the record goes (console,
text file, JSONL file) and which priority range it cares about — so you can,
for example, mirror only errors to the console while writing everything to a file.

## Features

- **Levels with priorities** — built-in `row`, `debug`, `info`, `warning`,
  `error`, `critical`, or define your own with `add_level()`.
- **Priority filtering per writer** — each writer accepts a configurable
  `[min_priority, max_priority]` range.
- **Custom line format** — any `str.format` template with placeholders like
  `{date_time}`, `{level}`, `{message}`; validated at construction time, so a
  broken format fails immediately, not mid-run.
- **Multiple destinations** — console, plain text files, JSONL files. One
  writer can handle several paths at once.
- **Levels as methods** — after `add_level('trace', 5)` you can call
  `v.trace('...')` directly.
- **Zero dependencies** — standard library only.

## Installation

Copy `vigil.py` into your project. That's it — the library is a single module.

## Quick start

```python
from vigil import Vigil, ConsoleWriter, FileWriter, JsonlWriter

v = Vigil()

v.add_writer(ConsoleWriter())                  # everything to stdout
v.add_writer(FileWriter('Logs/app.log'))       # everything to a text file
v.add_writer(JsonlWriter('Logs/app.jsonl',     # errors and above to JSONL
                         min_priority=40))

v.info('Application started')
v.warning('Disk space below 10%')
v.error('Failed to connect to database')

v.close_writers()   # close all files when done
```

Console output:

```
[2026-12-19 23:41:02:123456 +0300] [+] Application started
[2026-12-19 23:41:02:124000 +0300] [!] Disk space below 10%
[2026-12-19 23:41:02:124500 +0300] [X] Failed to connect to database
```

## Writers

| Class            | Destination   | Notes                                                      |
|------------------|---------------|------------------------------------------------------------|
| `ConsoleWriter`  | stdout        | Formatted text lines.                                      |
| `FileWriter`     | text file(s)  | Append mode, parent directories created on init.           |
| `JsonlWriter`    | JSONL file(s) | One JSON object per line; ignores `line_format` by design. |

All writers accept:

- `line_format` — output template for text writers (see below);
- `min_priority` / `max_priority` — the inclusive priority range they accept.

## Line format

The default format is `[{date_time}] {level_symbol} {message}`.

Available placeholders:

| Placeholder        | Meaning                      | Example                         |
|--------------------|------------------------------|---------------------------------|
| `{date_time}`      | Local timestamp + GMT offset | `2026-12-19 23:41:02:123 +0300` |
| `{level}`          | Level name                   | `error`                         |
| `{level_symbol}`   | Level marker                 | `[X]`                           |
| `{level_priority}` | Numeric priority             | `40`                            |
| `{message}`        | Log message                  | `Failed to connect`             |

Example:

```python
FileWriter('app.log', line_format='[{date_time}] {level}: {message}')
```

Placeholders are validated when the writer is created — an unknown field
raises `ValueError` immediately instead of failing on the first log call.

## Custom levels

```python
v.add_level('trace', priority=5, symbol='[T]')
v.trace('very detailed message')       # works right after add_level()
```

Arguments:

- `priority` — numeric weight used by writer filters;
- `symbol` — marker rendered via `{level_symbol}`;
- `always_write` — if `True`, the record bypasses writer priority filters
  (useful for user-facing output like the built-in `row` level).

Levels that already exist, are not valid identifiers, or collide with existing
attributes raise `ValueError`.

## Class structure

```text
Vigil                                     # central logger
├── __init__(default_date_time_format, default_levels)
├── add_writer(writer)
├── close_writers()
├── add_level(level, priority, symbol, always_write)
├── log(level, message)
├── row / debug / info / warning / error / critical (message)
├── form_date_time() -> str
└── _send(level, message)

Writer                                    # base class: formatting + filtering
├── __init__(line_format, min_priority, max_priority)
├── form_paths(paths) -> list[str]
├── form_line(record) -> str
├── write(record)                         # abstract
├── close()                               # hook for file writers
└── flush()                               # hook for file writers
    ├── ConsoleWriter(Writer)             # stdout output
    └── BaseFileWriter(Writer)            # file handles, close/flush
        ├── FileWriter(BaseFileWriter)    # formatted text files
        └── JsonlWriter(BaseFileWriter)   # JSONL output
```

## Built-in levels

| Level      | Symbol  | Priority | Always written |
|------------|---------|----------|----------------|
| `row`      | (empty) | 0        | yes            |
| `debug`    | `[~]`   | 10       | no             |
| `info`     | `[+]`   | 20       | no             |
| `warning`  | `[!]`   | 30       | no             |
| `error`    | `[X]`   | 40       | no             |
| `critical` | `[!X!]` | 50       | no             |

`row` is meant for raw user-facing output: it carries no symbol and is never
filtered by writer priorities.

## API notes

- `Vigil.log(level, message)` raises `RuntimeError` after `close_writers()`
  and `ValueError` for unregistered levels.
- `close_writers()` closes all attached writers and detaches them; the Vigil
  instance refuses further logging afterwards. This is intentional: writing
  to closed files would silently lose records.
- Timestamps are local time with a GMT offset suffix; the format is
  configurable via `Vigil(default_date_time_format=...)`.

## License

MIT (or your choice — pick one before publishing).
