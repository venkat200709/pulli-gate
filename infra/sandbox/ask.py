import json
import socket
import sys
import time

SOCKET = "/tmp/watch.sock"
READY_SECONDS = 60


def ask():
    given = json.dumps(json.load(sys.stdin))
    until = time.monotonic() + READY_SECONDS
    while True:
        talk = socket.socket(socket.AF_UNIX)
        try:
            talk.connect(SOCKET)
            break
        except OSError:
            talk.close()
            if time.monotonic() > until:
                raise SystemExit("the watch is not running") from None
            time.sleep(0.1)
    with talk, talk.makefile("rw") as lines:
        lines.write(given + "\n")
        lines.flush()
        for line in lines:
            sys.stdout.write(line)
            sys.stdout.flush()


if __name__ == "__main__":
    ask()
