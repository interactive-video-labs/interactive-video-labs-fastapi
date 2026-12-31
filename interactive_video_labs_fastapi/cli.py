from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys
import uvicorn

REPO_ROOT = Path(__file__).resolve().parent.parent


def _ensure_repo_on_path() -> None:
    root_str = str(REPO_ROOT)
    if root_str not in sys.path:
        sys.path.insert(0, root_str)


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ivlabs-fastapi",
        description="Run the interactive-video-labs FastAPI server.",
    )
    parser.add_argument(
        "--app",
        default=os.getenv("IVLABS_FASTAPI_APP", "interactive_video_labs_fastapi.main:app"),
        help="ASGI app import path (default: interactive_video_labs_fastapi.main:app)",
    )
    parser.add_argument(
        "--host",
        default=os.getenv("HOST", "127.0.0.1"),
        help="Bind host (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.getenv("PORT", "8000")),
        help="Bind port (default: 8000)",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        default=_env_bool("RELOAD", True),
        help="Enable auto-reload (default from RELOAD env or true)",
    )
    parser.add_argument(
        "--no-reload",
        action="store_false",
        dest="reload",
        help="Disable auto-reload",
    )
    parser.add_argument(
        "--reload-dir",
        action="append",
        dest="reload_dirs",
        default=None,
        help="Directory to watch for reloads (defaults to repo root)",
    )
    parser.add_argument(
        "--log-level",
        default=os.getenv("LOG_LEVEL", "info"),
        help="Uvicorn log level (default: info)",
    )
    return parser


def main(argv: list[str] | None = None) -> None:
    _ensure_repo_on_path()
    args = _build_parser().parse_args(argv)

    reload_dirs = args.reload_dirs if args.reload_dirs else [str(REPO_ROOT)]

    uvicorn.run(
        args.app,
        host=args.host,
        port=args.port,
        reload=args.reload,
        reload_dirs=reload_dirs if args.reload else None,
        log_level=args.log_level,
    )


if __name__ == "__main__":
    main()