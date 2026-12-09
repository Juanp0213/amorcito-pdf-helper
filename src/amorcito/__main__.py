"""Console entry point (filled in at step 7)."""

from amorcito import netguard


def main() -> int:
    netguard.install()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
