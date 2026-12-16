"""Command line interface for logframes."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence

from logframes import __version__
from logframes.errors import InputError, LogFramesError
from logframes.frames import analyze
from logframes.loader import load_files
from logframes.model import Options
from logframes.parsers import FORMATS
from logframes.render import (
    frames_to_dict,
    render_check,
    render_frames,
    render_stats,
    stats_to_dict,
)
from logframes.timeutil import parse_timestamp


class CliParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        sys.stderr.write("logframes: {}\n".format(message))
        raise SystemExit(2)


def dump_json(data: Dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(data, indent=2) + "\n")


def _positive_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer") from None
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def _non_negative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("must be an integer") from None
    if value < 0:
        raise argparse.ArgumentTypeError("must be at least 0")
    return value


def build_parser() -> CliParser:
    parser = CliParser(
        prog="logframes",
        description=(
            "Group journald JSON, nginx access/error and JSON-line logs into deterministic "
            "incident frames using fixed-window error counts."
        ),
    )
    parser.add_argument("--version", action="version", version="logframes {}".format(__version__))
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="emit JSON instead of text (accepted before or after the subcommand)",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")

    common = CliParser(add_help=False)
    common.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS,
        help="emit JSON instead of text",
    )
    analysis = CliParser(add_help=False)
    analysis.add_argument(
        "--format",
        choices=FORMATS,
        default="auto",
        help="input format (default: auto per line)",
    )
    analysis.add_argument(
        "--window",
        type=_positive_int,
        default=60,
        metavar="SECONDS",
        help="fixed window size in seconds (default: 60)",
    )
    analysis.add_argument(
        "--threshold",
        type=_positive_int,
        default=3,
        metavar="N",
        help="error events in a window needed to mark it hot (default: 3)",
    )
    analysis.add_argument(
        "--gap",
        type=_non_negative_int,
        default=0,
        metavar="SECONDS",
        help="quiet seconds allowed between hot windows of one frame (default: 0)",
    )
    analysis.add_argument(
        "--top",
        type=_positive_int,
        default=5,
        metavar="N",
        help="number of message signatures to show (default: 5)",
    )
    analysis.add_argument("--since", metavar="TS", help="include events at or after TS")
    analysis.add_argument("--until", metavar="TS", help="include events before TS")

    frames = subparsers.add_parser(
        "frames",
        parents=[common, analysis],
        help="list incident frames",
        description=(
            "Group error events into windowed incident frames and print each frame with "
            "counts, services and top message signatures."
        ),
    )
    frames.add_argument("files", metavar="FILE", nargs="+", help="log file (or - for stdin)")
    frames.set_defaults(func=cmd_frames)

    check = subparsers.add_parser(
        "check",
        parents=[common, analysis],
        help="print one line per incident frame and exit 1 when any frame exists",
        description=(
            "Print a compact line for each incident frame. Exits 1 when at least one "
            "frame is reported and 0 when there are none."
        ),
    )
    check.add_argument("files", metavar="FILE", nargs="+", help="log file (or - for stdin)")
    check.set_defaults(func=cmd_check)

    stats = subparsers.add_parser(
        "stats",
        parents=[common, analysis],
        help="summarize events, services, signatures and window statistics",
        description="Print event counts, time range, services, top signatures and window statistics.",
    )
    stats.add_argument("files", metavar="FILE", nargs="+", help="log file (or - for stdin)")
    stats.set_defaults(func=cmd_stats)

    return parser


def _options(args: argparse.Namespace) -> Options:
    since: Optional[float] = None
    until: Optional[float] = None
    if args.since is not None:
        try:
            since = parse_timestamp(args.since)
        except ValueError as exc:
            raise InputError("invalid --since value: {}".format(exc)) from exc
    if args.until is not None:
        try:
            until = parse_timestamp(args.until)
        except ValueError as exc:
            raise InputError("invalid --until value: {}".format(exc)) from exc
    if since is not None and until is not None and since >= until:
        raise InputError("--since must be earlier than --until")
    return Options(
        format=args.format,
        window=args.window,
        threshold=args.threshold,
        gap=args.gap,
        top=args.top,
        since=since,
        until=until,
    )


def _analyze(args: argparse.Namespace) -> Any:
    options = _options(args)
    for name in args.files:
        if name != "-":
            path = Path(name)
            if not path.exists():
                raise InputError("cannot read {}: no such file".format(path))
            if path.is_dir():
                raise InputError("cannot read {}: is a directory".format(path))
    events, issues = load_files(args.files, options.format)
    return analyze(events, issues, args.files, options)


def cmd_frames(args: argparse.Namespace) -> int:
    analysis = _analyze(args)
    if args.json:
        dump_json(frames_to_dict(analysis))
    else:
        sys.stdout.write(render_frames(analysis))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    analysis = _analyze(args)
    if args.json:
        dump_json(frames_to_dict(analysis))
    else:
        sys.stdout.write(render_check(analysis))
    return 0 if analysis.ok else 1


def cmd_stats(args: argparse.Namespace) -> int:
    analysis = _analyze(args)
    if args.json:
        dump_json(stats_to_dict(analysis))
    else:
        sys.stdout.write(render_stats(analysis))
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    if not getattr(args, "command", None):
        parser.error("a command is required (frames, check, stats)")
    try:
        return int(args.func(args))
    except LogFramesError as exc:
        sys.stderr.write("logframes: {}\n".format(exc))
        return exc.exit_code
