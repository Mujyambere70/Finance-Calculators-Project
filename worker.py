"""
worker.py - the background work as its own always-on process (CalcWise version 1.5).

Normally every web process starts a worker thread (jobs.py). On Fly.io a web machine stops when nobody visits, so
e-mails, SMS and alerts then wait for the next visitor. With a separate worker they leave on time:

    fly.toml:   [processes]
                  app = "gunicorn -w 2 -b 0.0.0.0:8080 app:app"
                  worker = "python worker.py"
                [env] ... and for the app process CALCWISE_WORKER = "0" (see the comments in fly.toml)
    then:       fly scale count worker=1

The separate worker looks at the outbox every 60 seconds (not 20), so the Neon database can still rest a little.
"""

import os
import signal
import sys

os.environ["CALCWISE_WORKER"] = "0"          # create_app() must not start a second worker thread here

import jobs  # noqa: E402
from app import create_app  # noqa: E402


def main():
    app = create_app()
    w = jobs.Worker(app.store, app.fx, interval=int(os.environ.get("WORKER_SECONDS", "60")), scheduled=app.scheduled,
                    mode="process")
    signal.signal(signal.SIGTERM, lambda *a: w.stop.set())
    print("CalcWise worker started", flush=True)
    w.tick()
    w.run()                                   # in the foreground, until SIGTERM
    print("CalcWise worker stopped", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
