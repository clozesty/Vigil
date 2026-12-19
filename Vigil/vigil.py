"""Vigil 1.0.0 — a tiny logging library.

Core idea: a Vigil object builds records and fans them out to attached
Writers. Each writer decides where the record goes (console, file, jsonl)
and which priority range it cares about.
"""
"""Example:
        v = Vigil()
        v.add_writer(ConsoleWriter(min_priority=30))
        v.info('hello')   # filtered out (priority 20 < 30)
        v.error('oops')   # printed

    Custom levels become methods automatically:
        v.add_level('trace', 5)
        v.trace('...')    # works after add_level
"""
"""
Structure of classes:
Vigil
"""

import datetime
import time
import os
import json
import string


class Writer:
    """Base class for all output destinations.

    Knows how to format a record into a text line and how to filter records
    by priority range. Subclasses only implement write(); close() and
    flush() are no-ops here and exist purely as hooks for file-based writers.
    """

    # every placeholder a line_format may reference; checked in __init__
    # so a broken format fails at construction, not at the first log call
    KNOWN_FIELDS = {'date_time', 'level', 'level_symbol', 'message', 'level_priority'}

    def __init__(self, line_format: str = '[{date_time}] {level_symbol} {message}',
                 min_priority: int = 0,
                 max_priority: float = float('inf')
                 ) -> None:
        """Initialize the writer.

        Args:
            line_format: template for the output line. Placeholders are
                filled from the record dict, so only KNOWN_FIELDS names are legal.
            min_priority: lowest record priority this writer accepts (inclusive).
            max_priority: highest record priority this writer accepts (inclusive).

        Raises:
            ValueError: if line_format references a field outside KNOWN_FIELDS.
        """
        # validate before assigning anything: a half-built writer is worse than no writer
        for _, field, _, _ in string.Formatter().parse(line_format):
            if field is not None and field not in self.KNOWN_FIELDS:
                raise ValueError(f'Unknown field {field!r} in line format. All: date_time, level, level_symbol, message, level_priority')
        self.min_priority = min_priority
        self.max_priority = max_priority
        self.line_format = line_format

    def form_paths(self, paths: str | list[str] | tuple[str, ...]) -> list[str]:
        """Normalize paths to a list and create missing parent directories.

        Accepts a single string as well as any iterable of strings.

        Returns:
            A list of paths, always a fresh list.
        """
        paths = [paths] if isinstance(paths, str) else list(paths)

        for path in paths:
            dir_name = os.path.dirname(path)
            if dir_name:
                os.makedirs(dir_name, exist_ok=True)

        return paths

    def form_line(self, record: dict[str, str | int]) -> str:
        """Render a record into a text line using line_format.

        Safe to call with any validated format: all placeholders are
        guaranteed to exist in the record, so format() cannot raise KeyError.
        """
        return self.line_format.format(**record) + '\n'

    def write(self, record: dict[str, str | int]) -> None:
        """Abstract method: every subclass implements its own output logic."""

    def close(self) -> None:
        """Release resources. File-based writers override this."""

    def flush(self) -> None:
        """Flush buffers if needed (files, for example)."""


class Vigil:
    """Central logger: builds records and dispatches them to writers."""

    default_levels = {
        'row': {'symbol': '', 'priority': 0, 'always_write': True},
        'debug': {'symbol': '[~]', 'priority': 10, 'always_write': False},
        'info': {'symbol': '[+]', 'priority': 20, 'always_write': False},
        'warning': {'symbol': '[!]', 'priority': 30, 'always_write': False},
        'error': {'symbol': '[X]', 'priority': 40, 'always_write': False},
        'critical': {'symbol': '[!X!]', 'priority': 50, 'always_write': False},
    }
    default_date_time_format = '%Y-%m-%d %H:%M:%S:%f'

    def __init__(self,
                 default_date_time_format: str = '%Y-%m-%d %H:%M:%S:%f',
                 default_levels: dict[str, dict[str, str | int]] | None = None
                 ) -> None:
        """Initialize the logger.

        Args:
            default_date_time_format: strftime pattern used in every record.
            default_levels: replacement for default_levels. Each entry must
                define 'priority'; 'symbol' and 'always_write' are optional.
                Pass None to keep the built-in set.

        Raises:
            ValueError: if a custom level lacks a 'priority' key.
        """
        self.default_date_time_format = default_date_time_format
        self.closed_writers = False
        self.writers = []

        if default_levels is not None:
            for name, params in default_levels.items():
                if 'priority' not in params:
                    raise ValueError(f'The {name!r} level does not have a specified priority.')
            self.default_levels = default_levels

    def __getattr__(self, name: str):
        """Resolve level names into logging methods (v.info, v.debug, ...).

        Called only when normal attribute lookup fails, i.e. for anything
        that is not a real method or field — so we treat the name as a level.
        """
        if name not in self.default_levels:
            raise AttributeError(f'Class Vigil does not have the attribute: {name!r}. Create it with add_level() method')

        def method(message: str) -> None:
            self.log(name, message)

        return method

    def form_date_time(self) -> str:
        """Return the current timestamp formatted per default_date_time_format, with a GMT offset suffix."""
        now = datetime.datetime.now()
        gmt = time.strftime('%z', time.gmtime())
        date_time = f'{now.strftime(self.default_date_time_format)} {gmt}'
        return date_time

    def add_writer(self, writer: Writer) -> None:
        """Attach a writer. Records will be sent to it starting from the next log call."""
        self.writers.append(writer)

    def close_writers(self) -> None:
        """Close every attached writer and detach them.

        After this call the Vigil instance refuses to log: this is a one-way door,
        intentional — writing to closed files would silently lose records.
        """
        for writer in self.writers:
            writer.close()
        self.writers = []
        self.closed_writers = True

    def _send(self, level: str, message: str) -> None:
        """Build a record from a validated level and fan it out to writers.

        A record reaches a writer either if the level is always_write
        (user-facing output like 'row') or its priority falls into the
        writer's [min_priority, max_priority] range.
        """
        date_time = self.form_date_time()
        level_symbol = self.default_levels[level].get('symbol', '')
        level_priority = self.default_levels[level]['priority']
        level_always_write = self.default_levels[level].get('always_write', False)

        record = {'date_time': date_time,
                  'level': level,
                  'level_symbol': level_symbol,
                  'message': message,
                  'level_priority': int(level_priority)
                  }

        for writer in self.writers:
            if level_always_write or writer.min_priority <= record['level_priority'] <= writer.max_priority:
                writer.write(record=record)

    def add_level(self, level: str, priority: int, symbol: str = '', always_write: bool = False) -> None:
        """Register a new level and expose it as a method (v.<level>(...)).

        Args:
            level: level name; must be a valid identifier so it can be called.
            priority: numeric weight used for writer filtering.
            symbol: short marker rendered by {level_symbol} in line_format.
            always_write: if True, the record bypasses writer priority filters.

        Raises:
            ValueError: if the level already exists, is not a valid
                identifier, or collides with an existing attribute.
        """
        if level in self.default_levels:
            raise ValueError(f'Level {level!r} already exists')
        if not level.isidentifier():
            raise ValueError(f'Level {level!r} is not a valid identifier')
        # hasattr would also find methods like 'log' — shadowing them would be fatal
        if hasattr(self, level):
            raise ValueError(f'Level {level!r} conflicts with an existing attribute')
        self.default_levels[level] = {'symbol': symbol, 'priority': priority, 'always_write': always_write}

    def log(self, level: str, message: str) -> None:
        """Log a message with an explicit level name.

        Args:
            level: name of a registered level.
            message: record text.

        Raises:
            RuntimeError: if close_writers() has already been called.
            ValueError: if level is not registered.
        """
        if self.closed_writers:
            raise RuntimeError('All writers was closed: logging after close_writers() is not possible.')
        if level not in self.default_levels:
            raise ValueError(f'Unknown level: {level!r}')
        self._send(level, message)

    def row(self, message: str) -> None:
        """Log a raw line: no symbol, always written, ignoring writer filters."""
        self.log(level='row', message=message)

    def debug(self, message: str) -> None:
        """Log a debug message (priority 10)."""
        self.log(level='debug', message=message)

    def info(self, message: str) -> None:
        """Log an info message (priority 20)."""
        self.log(level='info', message=message)

    def warning(self, message: str) -> None:
        """Log a warning message (priority 30)."""
        self.log(level='warning', message=message)

    def error(self, message: str) -> None:
        """Log an error message (priority 40)."""
        self.log(level='error', message=message)

    def critical(self, message: str) -> None:
        """Log a critical message (priority 50)."""
        self.log(level='critical', message=message)


class BaseFileWriter(Writer):
    """Common machinery for writers that keep files open.

    Opens every path in append mode, creating parent directories on the way.
    Subclasses only implement write(); the base provides close() and flush().
    """

    def __init__(self,
                 paths: str | list[str] | tuple[str, ...],
                 encoding: str = 'utf-8',
                 line_format: str = '[{date_time}] {level_symbol} {message}',
                 min_priority: int = 0,
                 max_priority: float = float('inf')) -> None:
        """Initialize file handles.

        Args:
            paths: one path or an iterable of paths; each gets its own handle.
            encoding: text encoding for all files.
            line_format, min_priority, max_priority: passed through to Writer.

        Raises:
            ValueError: if line_format is invalid (see Writer).
        """
        super().__init__(line_format=line_format,
                         min_priority=min_priority,
                         max_priority=max_priority)

        self.encoding = encoding
        self.paths = self.form_paths(paths)

        self._files = []
        for path in self.paths:
            self._files.append(open(path, 'a', encoding=self.encoding))

    def close(self) -> None:
        """Close all open handles and drop them."""
        for file in self._files:
            file.close()
        self._files = []

    def flush(self) -> None:
        """Flush all open handles without closing them."""
        for file in self._files:
            file.flush()


class ConsoleWriter(Writer):
    """Writes formatted lines to stdout."""

    def write(self, record: dict[str, str | int]) -> None:
        print(self.form_line(record), end='')


class FileWriter(BaseFileWriter):
    """Writes formatted text lines to one or more files."""

    def write(self, record: dict[str, str | int]) -> None:
        for file in self._files:
            file.write(self.form_line(record))


class JsonlWriter(BaseFileWriter):
    """Writes one JSON object per line (JSONL).

    Ignores line_format by design: the record is serialized as structured
    data, not formatted as text.
    """

    def write(self, record: dict[str, str | int]) -> None:
        # rebuild instead of dumping record as-is: guards against new fields
        # leaking into the jsonl schema unexpectedly
        entry = {
            'date_time': record['date_time'],
            'level': record['level'],
            'level_symbol': record['level_symbol'],
            'level_priority': record['level_priority'],
            'message': record['message']
        }
        line = json.dumps(entry, ensure_ascii=False) + '\n'

        for file in self._files:
            file.write(line)