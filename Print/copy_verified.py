#!/usr/bin/env python3
"""Copy file data without metadata, then verify SHA-256 before replacement."""

import argparse
import hashlib
import os
from pathlib import Path
import tempfile


def copy_verified(source, destination, expected_sha256=None):
    source = Path(source).expanduser()
    destination = Path(destination).expanduser()
    if source.resolve() == destination.resolve():
        raise ValueError("Source and destination must differ")
    if destination.is_dir():
        raise ValueError("Destination must be a file path")
    if expected_sha256 is not None:
        expected_sha256 = expected_sha256.strip().lower()
        if len(expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in expected_sha256):
            raise ValueError("Expected SHA-256 must contain 64 hexadecimal characters")
    destination.parent.mkdir(parents=True, exist_ok=True)
    incoming_hash = hashlib.sha256()
    fd, temporary = tempfile.mkstemp(dir=destination.parent, suffix=".partial")
    try:
        with os.fdopen(fd, "wb") as target, source.open("rb") as incoming:
            for chunk in iter(lambda: incoming.read(1024 * 1024), b""):
                incoming_hash.update(chunk)
                target.write(chunk)
            target.flush()
            os.fsync(target.fileno())
        digest = incoming_hash.hexdigest()
        if expected_sha256 is not None and digest != expected_sha256:
            raise ValueError("Source data does not match the published SHA-256")
        copied_hash = hashlib.sha256()
        with Path(temporary).open("rb") as copied:
            for chunk in iter(lambda: copied.read(1024 * 1024), b""):
                copied_hash.update(chunk)
        if copied_hash.hexdigest() != digest:
            raise OSError("Copied data failed SHA-256 verification")
        os.replace(temporary, destination)
        return digest
    finally:
        Path(temporary).unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sha256", help="Published SHA-256 to verify before replacement")
    args = parser.parse_args()
    try:
        digest = copy_verified(args.source, args.destination, args.sha256)
    except (OSError, ValueError) as error:
        raise SystemExit(str(error)) from None
    print(f"{digest}  {args.destination.expanduser()}")


if __name__ == "__main__":
    main()
