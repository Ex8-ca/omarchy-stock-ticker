#!/usr/bin/env python3
"""JSON bridge for Stock Ticker's graphical settings panel (no network I/O)."""

import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sys
import tempfile

PATH = Path.home() / '.config/omarchy/stock-ticker.json'
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
MAX_CONFIG = 128 * 1024
SYMBOL = re.compile(r'[A-Z0-9.^=\-]{1,32}')
TIME = re.compile(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]')


def read_config():
    try:
        with PATH.open('rb') as file:
            content = file.read(MAX_CONFIG + 1)
    except FileNotFoundError:
        return {}, ''
    if len(content) > MAX_CONFIG:
        raise ValueError('The settings file is too large to edit.')
    try:
        config = json.loads(content)
    except (ValueError, RecursionError):
        raise ValueError('The settings file is not valid JSON. Fix it before saving.') from None
    if not isinstance(config, dict):
        raise ValueError('The settings file must contain a JSON object.')
    return config, hashlib.sha256(content).hexdigest()


def read_form():
    config, revision = read_config()
    schedule = config.get('schedule')
    scheduled = isinstance(schedule, dict)
    schedule = schedule if scheduled else {}
    days = schedule.get('days')
    symbols = config.get('symbols')
    return {
        'revision': revision,
        'symbols': ', '.join(map(str, symbols)) if isinstance(symbols, list) else '',
        'scheduled': scheduled,
        'start': str(schedule.get('start', '00:00' if scheduled else '06:00')),
        'end': str(schedule.get('end', '24:00' if scheduled else '17:00')),
        'days': ([day for day in DAYS if any(str(d).lower()[:3] == day for d in days)]
                 if isinstance(days, list) else list(DAYS if scheduled else DAYS[:5])),
        'alertPercent': str(config.get('alertPercent', 5)),
        'alertWindowMinutes': str(config.get('alertWindowMinutes', 15)),
    }


def positive(value, label):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        number = 0
    if not math.isfinite(number) or not 0 < number < sys.float_info.max / 60:
        raise ValueError(f'{label} must be a finite number greater than zero.')
    return int(number) if number.is_integer() else number


def edited_config(config, form):
    raw_symbols = re.split(r'[\s,]+', form['symbols'].strip()) if form['symbols'].strip() else []
    symbols = list(dict.fromkeys(symbol.upper() for symbol in raw_symbols))
    if any(not SYMBOL.fullmatch(symbol) for symbol in symbols):
        raise ValueError('Use valid ticker symbols such as AAPL, SHOP.TO, ^GSPC or BTC-USD.')
    if len(symbols) > 100:
        raise ValueError('Enter at most 100 distinct symbols.')
    config['symbols'] = symbols
    config['alertPercent'] = positive(form['alertPercent'], 'Alert threshold')
    config['alertWindowMinutes'] = positive(form['alertWindowMinutes'], 'Alert window')
    if form['scheduled']:
        start, end = form['start'].strip(), form['end'].strip()
        if not TIME.fullmatch(start) or not (TIME.fullmatch(end) or end == '24:00'):
            raise ValueError('Use HH:MM in 24-hour time. Only the end can be 24:00.')
        if start == end:
            raise ValueError('Start and end must differ. Use 00:00–24:00 for all day.')
        days = [day for day in DAYS if day in form['days']]
        if not days:
            raise ValueError('Choose at least one day for the schedule.')
        schedule = config.get('schedule')
        schedule = schedule.copy() if isinstance(schedule, dict) else {}
        schedule.update(start=start, end=end, days=days)
        config['schedule'] = schedule
    else:
        config.pop('schedule', None)
    return config


def write_config(config):
    """Replace the config atomically; the ticker never reads a partial write."""
    PATH.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=PATH.parent,
                                     prefix='.stock-ticker-', delete=False) as file:
        temporary = Path(file.name)
        try:
            json.dump(config, file, indent=2)
            file.write('\n')
            file.flush()
            os.fsync(file.fileno())
            file.close()
            os.replace(temporary, PATH)
        finally:
            temporary.unlink(missing_ok=True)


def save_form(form):
    PATH.parent.mkdir(parents=True, exist_ok=True)
    # O_NOFOLLOW: a symlink planted at the predictable lock path must not be followed.
    fd = os.open(PATH.with_suffix('.lock'), os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        config, revision = read_config()
        if form['revision'] != revision:
            raise ValueError('Settings changed on disk. Cancel and reopen before saving.')
        write_config(edited_config(config, form))


def main():
    try:
        command, *args = sys.argv[1:]
        if command == 'read' and not args:
            result = {'form': read_form()}
        elif command == 'save' and len(args) == 1:
            save_form(json.loads(args[0]))
            result = {'saved': True}
        else:
            raise ValueError('Unknown settings command.')
    except (ValueError, KeyError, TypeError) as error:
        result = {'error': str(error)}
    except OSError:
        result = {'error': 'Cannot access stock-ticker.json. Check its file and directory permissions.'}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
