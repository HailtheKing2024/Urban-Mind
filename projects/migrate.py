"""Explain how to migrate local projects through the authenticated app."""

import argparse

from projects.storage import migrate_local_projects_to_convex


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="copy projects after the default dry-run; local JSON files are retained",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="replace conflicting Convex projects (requires --apply)",
    )
    args = parser.parse_args()
    if args.overwrite and not args.apply:
        parser.error("--overwrite requires --apply")

    parser.error(
        "Local project migration now requires a signed-in account. "
        "Open UrbanMind, sign in, and use Import local projects."
    )


if __name__ == "__main__":
    main()
