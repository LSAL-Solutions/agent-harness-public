"""The estate console's Work board, in the harness's Postgres: its database.

Projects, then epics, then issues, as the console's `QuantlayWorkV1` contract has them (estate-dashboard
`lib/console/model/work.dart`). The tables and the rules live in Postgres (`board.sql`, schema `work`), so
everyone who changes the board goes through the same functions:

- agents, as files under `/board/` (`BoardBackend` in `backend/board_files.py`), over a direct connection
  (`Board`, here);
- the console, through NpgsqlRest, which serves `work.board()`, `work.intents()` and `work.changes()` as
  `GET /api/work`, `POST /api/work/intents` and `GET /api/work/changes?since=N`. The last answers as soon as
  the board moves past version N, whoever moved it, so the console shows an agent's change as it lands.

The rules are the ops service's (quantlay-agent `ops/work.py`): the same intents, fields, replies and refusal
codes. `python -m agent_harness.backend.board setup` creates or updates the schema (with `--api-role work_api`,
also NpgsqlRest's login, which may run the three endpoints and nothing else; with `--import-from URL`, the ops
service's board, the first time); `load FILE` moves a board in from a file.
"""

import json
from importlib.resources import files

SQL = files("agent_harness.backend").joinpath("board.sql")
CONTRACT = "QuantlayWorkV1"
STATUSES = ("inbox", "backlog", "todo", "doing", "review", "done")
KINDS = ("feat", "fix", "chore", "alert")


class BoardRefusal(Exception):
    """A change the board won't take: `code` as the console reads it (`WORK_NOT_FOUND`), `detail` in words,
    `status` the HTTP status NpgsqlRest answers the console with."""

    def __init__(self, code, detail, status=400):
        super().__init__(detail)
        self.code, self.detail, self.status = code, detail, status


class Board:
    """The board in the database at `conninfo` (a libpq connection string), one connection per call; without one, the
    deployment's (`database_address()`), read at each call."""

    def __init__(self, conninfo=None):
        self.conninfo = conninfo

    @property
    def address(self):
        return self.conninfo or database_address()

    def _call(self, sql, params=()):
        import psycopg
        try:
            with psycopg.connect(self.address, autocommit=True) as conn:
                return conn.execute(sql, params).fetchone()[0]
        except psycopg.Error as exc:
            state = getattr(exc, "sqlstate", None) or ""
            if state.startswith("WK") and exc.diag.message_hint:
                raise BoardRefusal(exc.diag.message_hint, exc.diag.message_primary, int(state[2:])) from None
            raise

    def setup(self):
        """Create the `work` schema, or bring its functions up to date. Safe to run again."""
        import psycopg
        with psycopg.connect(self.address, autocommit=True) as conn:
            conn.execute(SQL.read_text())

    def grant_api(self, role, password):
        """Make `role` a login that may run the console's three endpoints (`work.board`, `work.intents`,
        `work.changes`) and nothing else in the schema: NpgsqlRest's. Creates it, or sets its password."""
        import psycopg
        from psycopg import sql
        with psycopg.connect(self.address, autocommit=True) as conn:
            exists = conn.execute("select 1 from pg_roles where rolname = %s", (role,)).fetchone()
            verb = "alter" if exists else "create"
            conn.execute(sql.SQL(verb + " role {} with login password {}").format(sql.Identifier(role),
                                                                                 sql.Literal(password)))
            conn.execute(sql.SQL("grant usage on schema work to {}").format(sql.Identifier(role)))
            conn.execute(sql.SQL("grant execute on function work.board(), work.intents(jsonb, json), "
                                 "work.changes(bigint, int) to {}").format(sql.Identifier(role)))

    def view(self):
        """The board as the console reads it: issues with their ages, and the version."""
        return self._call("select work.board()")

    def change(self, intents, *, actor):
        """Apply `intents` in order, all or none, as `actor`: {"replies", "changed", "version"}. A refusal
        raises `BoardRefusal` and nothing is written."""
        return self._call("select work.apply_all(%s::jsonb, %s)", (json.dumps(list(intents)), actor))

    def load(self, board, *, actor):
        """Replace the stored board with `board` (a `QuantlayWorkV1` board); returns the new version."""
        return self._call("select work.load(%s::jsonb, %s)", (json.dumps(board), actor))


def database_address(env=None):
    """The board's database: `HARNESS_BOARD_DATABASE`, else agent-protocol's (`APS_DATABASE`), whose Postgres keeps
    the `work` schema beside the server's own tables."""
    import os
    env = os.environ if env is None else env
    for name in ("HARNESS_BOARD_DATABASE", "APS_DATABASE"):
        if env.get(name):
            return env[name]
    raise LookupError("the board's database is HARNESS_BOARD_DATABASE, or agent-protocol's APS_DATABASE: set one")


def main(argv=None):
    import argparse
    import os
    parser = argparse.ArgumentParser(prog="python -m agent_harness.backend.board",
                                     description="The Work board's schema in the harness's Postgres.")
    parser.add_argument("command", choices=["setup", "load"])
    parser.add_argument("file", nargs="?", help="load: a QuantlayWorkV1 board as JSON (the ops service's work_board)")
    parser.add_argument("--actor", default="migration")
    parser.add_argument("--api-role", help="setup: also make this login NpgsqlRest's, its password from WORK_API_PASSWORD")
    parser.add_argument("--import-from", metavar="URL",
                        help="setup: if the stored board was never written, load the board GET URL answers "
                             "(the ops service's /work), once")
    args = parser.parse_args(argv)
    try:
        board = Board(database_address())
    except LookupError as exc:
        raise SystemExit(str(exc)) from None
    board.setup()
    if args.api_role:
        if not os.environ.get("WORK_API_PASSWORD"):
            parser.error("--api-role needs WORK_API_PASSWORD")
        board.grant_api(args.api_role, os.environ["WORK_API_PASSWORD"])
        print(f"{args.api_role} may run the console's endpoints")
    if args.import_from and board.view()["version"] == 0:
        from urllib.request import Request, urlopen
        with urlopen(Request(args.import_from, headers={"Accept": "application/json"}), timeout=20) as response:
            print(f"imported from {args.import_from}: version {board.load(json.load(response), actor=args.actor)}")
    if args.command == "load":
        if not args.file:
            parser.error("load needs the board's JSON file")
        with open(args.file, encoding="utf-8") as f:
            print(f"loaded: version {board.load(json.load(f), actor=args.actor)}")
    else:
        print(f"the work schema is up to date: version {board.view()['version']}")


if __name__ == "__main__":
    main()
