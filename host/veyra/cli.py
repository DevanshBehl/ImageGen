"""veyra serve | veyra open | veyra pair"""
from __future__ import annotations

import argparse
import fcntl
import logging
import sys
import webbrowser

import uvicorn
from studio_inference.comfy import ComfyConfig, ComfyEngine

from . import auth
from .app import create_app
from .config import Config
from .db import open_database


def serve(config: Config) -> None:
    config.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    config.data_dir.chmod(0o700)
    lock = (config.data_dir / "host.lock").open("w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("VEYRA is already running.")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(name)s: %(message)s")
    engine = ComfyEngine(ComfyConfig(
        comfy_dir=config.comfy_dir, python=config.comfy_python, workflow=config.workflow,
        work_dir=config.data_dir / "engine"))
    _, sessions = open_database(config.data_dir / "veyra.db")
    print(f"VEYRA is running at http://127.0.0.1:{config.port}. Run 'veyra open' to use it.")
    # Local only: a phone will reach it through a private-network proxy on this Mac.
    # No access log, because it would record image IDs and file names.
    uvicorn.run(create_app(config, sessions, engine), host="127.0.0.1", port=config.port,
                access_log=False, log_level="warning", timeout_graceful_shutdown=5)


def new_code(config: Config) -> str:
    path = config.data_dir / "veyra.db"
    if not path.exists():
        sys.exit("Start VEYRA first with 'veyra serve'.")
    _, sessions = open_database(path)
    with sessions() as db:
        return auth.create_code(db)


def pair(config: Config) -> None:
    code = new_code(config)
    print(f"Pairing code: {code[:4]}-{code[4:]} (valid for 5 minutes, works once)")


def open_app(config: Config) -> None:
    """Open the app on this Mac, already paired. The code is after #, so it is never sent in a URL."""
    webbrowser.open(f"http://127.0.0.1:{config.port}/#pair={new_code(config)}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="veyra")
    parser.add_argument("command", choices=("serve", "open", "pair"))
    {"serve": serve, "open": open_app, "pair": pair}[parser.parse_args().command](Config())
