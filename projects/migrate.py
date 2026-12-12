"""Safely copy existing local project files into the configured Convex deployment."""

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

    result = migrate_local_projects_to_convex(
        dry_run=not args.apply,
        overwrite=args.overwrite,
    )
    if args.apply:
        print(
            f"Copied {result['copied']} project(s) to Convex; "
            f"{result['already_present']} already matched. Local files were kept."
        )
    else:
        print(
            f"Dry run: {result['to_copy']} project(s) would be copied; "
            f"{result['already_present']} already match. Run with --apply to upload."
        )


if __name__ == "__main__":
    main()
