"""Overwrite the local Canvas snapshot.

A sync has to compare against the previous snapshot first. Use
sjtu_campus.canvas.load_snapshot and fetch_snapshot for that, then save_snapshot.
"""

from sjtu_campus.canvas import fetch_and_store


def main() -> None:
    fetch_and_store()


if __name__ == "__main__":
    main()
