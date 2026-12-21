"""Compatibility entry point for the supervised catalog runner."""

from phonedive.catalog import Driver, main, trial

__all__ = ["Driver", "main", "trial"]

if __name__ == "__main__":
    main()
