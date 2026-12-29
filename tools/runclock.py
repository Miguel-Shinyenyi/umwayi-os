"""Run one unittest module with the clock moved (n14, date bomb sweep).

    python3 -m tools.runclock 2027-01-02 tests.some_module
    python3 -m tools.runclock 2026-12-31,2027-01-02,2027-02-15 tests.some_module

The clock moves in process, before the test module imports: datetime.date.today, datetime.datetime now/today/utcnow
and time.time, gmtime, localtime, strftime. With several dates (comma separated) each date runs in its own child
process, one after the other. Exit 0 when every date passes. Not covered: a child process the test starts has the real
clock. Known false alarm: code that compares time.time() with a file mtime (stale locks, fresh records) sees the
shifted clock against the real mtime and fails at every shifted date. Check such a module with plain unittest first.
Stdlib only.
"""
import os
import subprocess
import sys


def shift_clock(day):
    """Move the clock to DAY (YYYY-MM-DD, noon UTC). Returns the shift in seconds."""
    import datetime as dt
    import time

    real_date, real_dt = dt.date, dt.datetime
    target = real_dt.fromisoformat(day + "T12:00:00+00:00")
    delta = target - real_dt.now(dt.timezone.utc)
    secs = delta.total_seconds()

    class ShiftedDateTime(real_dt):
        @classmethod
        def now(cls, tz=None):
            r = real_dt.now(tz) + delta
            return cls(r.year, r.month, r.day, r.hour, r.minute, r.second, r.microsecond, r.tzinfo)

        @classmethod
        def utcnow(cls):
            return cls.now(dt.timezone.utc).replace(tzinfo=None)

        @classmethod
        def today(cls):
            return cls.now()

    class ShiftedDate(real_date):
        @classmethod
        def today(cls):
            r = ShiftedDateTime.now()
            return cls(r.year, r.month, r.day)

    dt.datetime = ShiftedDateTime
    dt.date = ShiftedDate
    real_time, real_gm, real_local, real_fmt = time.time, time.gmtime, time.localtime, time.strftime
    time.time = lambda: real_time() + secs
    time.gmtime = lambda s=None: real_gm(real_time() + secs if s is None else s)
    time.localtime = lambda s=None: real_local(real_time() + secs if s is None else s)
    time.strftime = lambda f, t=None: real_fmt(f, time.localtime() if t is None else t)
    return secs


def run_one(day, module):
    shift_clock(day)
    import unittest
    prog = unittest.main(module=None, argv=["runclock", module], verbosity=0, exit=False)
    return 0 if prog.result.wasSuccessful() else 1


def main(argv):
    if len(argv) != 2:
        print("usage: python3 -m tools.runclock DATE[,DATE...] MODULE", file=sys.stderr)
        return 2
    days = [d for d in argv[0].split(",") if d]
    module = argv[1]
    if len(days) == 1:
        sys.path.insert(0, os.getcwd())
        return run_one(days[0], module)
    worst = 0
    for day in days:
        code = subprocess.run([sys.executable, "-B", "-m", "tools.runclock", day, module]).returncode
        print("runclock %s %s exit %d" % (day, module, code))
        worst = worst or code
    return worst


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
