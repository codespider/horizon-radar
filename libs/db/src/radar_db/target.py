"""Print the Aurora DSQL cluster named by DATABASE_URL, one value per line (host, port, database,
role, region), using the application's own validation. Used by `just db ... production`.
Prints nothing secret; a rejected URL exits with the reason (never the URL)."""

import os
import sys

from radar_db.db import ConfigError, dsql_target


def main() -> None:
    try:
        print(*dsql_target(os.environ.get("DATABASE_URL", "")), sep="\n")
    except ConfigError as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
