"""One-bit UDisks authorization lookup for the dedicated ThinOS seat."""
import json
from pathlib import Path
import socket
import sqlite3
import sys
from contextlib import closing


def storage_enabled(database):
    try:
        with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True, timeout=0.3)) as db:
            row = db.execute("SELECT document FROM settings WHERE id=1").fetchone()
            if row:
                return json.loads(row[0])["securityPolicy"]["storage"] is True
    except (sqlite3.Error, TypeError, KeyError, ValueError):
        pass
    return False


def check():
    # polkitd can request only the boolean. It cannot access the database or viewer token.
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(2)
        client.connect("/run/thinos-policy.sock")
        return client.recv(1) == b"1"


if __name__ == "__main__":
    if sys.argv[1:] == ["serve"]:
        print("1" if storage_enabled(Path("/var/lib/thinos/config.db")) else "0")
    elif sys.argv[1:] == ["check"]:
        print("allow" if check() else "deny")
    else:
        sys.exit(2)
