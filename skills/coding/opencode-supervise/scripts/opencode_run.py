#!/usr/bin/env python3
"""Run one OpenCode turn, or one acceptance check, and print a single status line.

Two subcommands:

  turn   Dispatch one bounded message to `opencode run` in a project folder,
         stream everything it prints into a log, and stop it when it hangs on
         a background job, times out, or is cancelled.

  check  Run an acceptance command (tests, build, a script) with a timeout and
         print a trimmed tail, so the caller judges real output and not a
         claim.

Both always print exactly one summary line, `status=... exit=... log=...`,
plus `cause=...` on a turn whose failure looks like a known cause.

Exit codes: 0 done/stopped, 1 failed, 2 timeout, 3 could not start,
4 cancelled, and for `check`: 0 pass, 1 fail, 2 timeout, 3 could not start.
"""

from __future__ import annotations

import argparse
import os
import re
import shlex
import signal
import subprocess
import sys
import threading
import time
import traceback

DEFAULT_MODEL = "opencode-go/deepseek-v4.1-flash#max"
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
BG_RE = re.compile(r"waiting for \d+ background job", re.I)
SESSION_RE = re.compile(r"^ses_[A-Za-z0-9._-]+$")

# A failed turn whose tail matches one of these gets a cause= hint.
CAUSES = (
    (
        "usage-limit",
        re.compile(
            r"usage limit|out of (?:credits|usage)|quota (?:exceeded|reached)|rate limit",
            re.I,
        ),
    ),
    (
        "model-access",
        re.compile(
            r"no access to (?:the )?model|model (?:is )?not (?:available|enabled)"
            r"|not authorized to use|permission denied for model",
            re.I,
        ),
    ),
    (
        "connection-reset",
        re.compile(
            r"connection reset|econnreset|socket hang up|network error|fetch failed",
            re.I,
        ),
    ),
    (
        "input-cancelled",
        re.compile(
            r"(?:request|input|permission)[^\n]{0,40}cancell?ed"
            r"|cancell?ed[^\n]{0,40}(?:request|input|permission)",
            re.I,
        ),
    ),
)

TAIL_KEEP = 40  # lines kept for cause detection


def now() -> float:
    return time.monotonic()


def clean(line: str) -> str:
    return ANSI_RE.sub("", line)


def strip_sep(argv: list[str]) -> list[str]:
    """Drop a leading `--` that argparse leaves in a REMAINDER list."""
    while argv and argv[0] == "--":
        argv = argv[1:]
    return argv


def write_atomic(path: str, text: str) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


def kill_group(proc: subprocess.Popen, wait: float = 10.0) -> None:
    """Stop the command and everything it started, without waiting forever."""
    if proc.poll() is not None:
        return
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(os.getpgid(proc.pid), sig)
        except (ProcessLookupError, PermissionError):
            return
        deadline = now() + wait
        while now() < deadline:
            if proc.poll() is not None:
                return
            time.sleep(0.05)


def detect_cause(tail: list[str]) -> str | None:
    text = "\n".join(tail[-TAIL_KEEP:])
    for name, pattern in CAUSES:
        if pattern.search(text):
            return name
    return None


# --------------------------------------------------------------------------- #
# turn
# --------------------------------------------------------------------------- #


class TurnState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.last_ts = now()
        self.waiting_on_job = False

    def note(self, line: str) -> None:
        with self.lock:
            self.last_ts = now()
            if BG_RE.search(line):
                self.waiting_on_job = True

    def idle_since(self) -> float:
        with self.lock:
            return now() - self.last_ts

    def on_job_wait(self) -> bool:
        with self.lock:
            return self.waiting_on_job


def run_turn(args: argparse.Namespace) -> int:
    project = os.path.abspath(os.path.expanduser(args.dir))
    if not os.path.isdir(project):
        print(f"error=no such folder dir={project}", flush=True)
        return 3
    if not SESSION_RE.match(args.session):
        print(
            "error=bad session id (must start with ses_ and use letters, digits, . _ -)"
            f" session={args.session}",
            flush=True,
        )
        return 3
    message = " ".join(args.message).strip()
    if not message:
        print("error=empty message", flush=True)
        return 3

    log_path = os.path.abspath(os.path.expanduser(args.out))
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)

    model = args.model or DEFAULT_MODEL
    cmd = ["opencode", "run", "--auto", "-s", args.session, "-m", model]
    if args.agent:
        cmd += ["--agent", args.agent]
    if args.title:
        cmd += ["--title", args.title]
    if args.archived:
        cmd.append("--archived")
    cmd.append(message)

    env = dict(os.environ)
    env["PWD"] = project  # opencode reads its folder from $PWD

    header = (
        "# opencode-supervise turn\n"
        f"# dir={project}\n"
        f"# session={args.session}\n"
        f"# model={model}\n"
        f"# message={message}\n"
        "# ---\n"
    )

    state = TurnState()
    tail: list[str] = []
    cancelled = {"flag": False}

    def on_term(_signum, _frame):
        cancelled["flag"] = True

    previous = signal.signal(signal.SIGTERM, on_term)
    try:
        with open(log_path, "w", encoding="utf-8") as log:
            log.write(header)
            log.flush()
            try:
                proc = subprocess.Popen(  # noqa: S603 - argv only, no shell
                    cmd,
                    cwd=project,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    errors="replace",
                    bufsize=1,
                    start_new_session=True,
                )
            except FileNotFoundError:
                print("error=opencode not on PATH", flush=True)
                return 3

            def pump() -> None:
                assert proc.stdout is not None
                for line in proc.stdout:
                    log.write(line)
                    log.flush()
                    plain = clean(line).rstrip("\n")
                    state.note(plain)
                    tail.append(plain)
                    if len(tail) > 400:
                        del tail[:200]

            reader = threading.Thread(target=pump, daemon=True)
            reader.start()

            started = now()
            status = "done"
            while True:
                if cancelled["flag"]:
                    status = "cancelled"
                    kill_group(proc)
                    break
                if proc.poll() is not None:
                    break
                if now() - started > args.timeout:
                    status = "timeout"
                    kill_group(proc)
                    break
                if state.on_job_wait() and state.idle_since() >= args.grace:
                    status = "stopped"  # hung on its own background job
                    kill_group(proc)
                    break
                time.sleep(0.1)

            reader.join(timeout=5)
            proc.wait(timeout=5)
    finally:
        signal.signal(signal.SIGTERM, previous)

    code = proc.returncode if proc.returncode is not None else -1
    if status == "cancelled":
        line, exit_code = f"status=cancelled exit={code} log={log_path}", 4
    elif status == "timeout":
        line, exit_code = f"status=timeout exit={code} log={log_path}", 2
    elif status == "stopped":
        line, exit_code = f"status=stopped exit={code} log={log_path}", 0
    elif code == 0:
        line, exit_code = f"status=done exit=0 log={log_path}", 0
    else:
        cause = detect_cause(tail)
        hint = f" cause={cause}" if cause else ""
        line, exit_code = f"status=failed exit={code}{hint} log={log_path}", 1

    if args.status_file:
        write_atomic(os.path.abspath(os.path.expanduser(args.status_file)), line + "\n")
    print(line, flush=True)
    return exit_code


def detach(args: argparse.Namespace) -> int:
    """Re-run this turn in its own session and return at once."""
    status_file = args.status_file or f"{os.path.abspath(os.path.expanduser(args.out))}.status"
    status_file = os.path.abspath(os.path.expanduser(status_file))
    log_path = os.path.abspath(os.path.expanduser(args.out))
    os.makedirs(os.path.dirname(log_path) or ".", exist_ok=True)
    open(log_path, "a", encoding="utf-8").close()  # its age says when the turn began

    child = [
        sys.executable,
        os.path.abspath(__file__),
        "turn",
        "--dir",
        args.dir,
        "--session",
        args.session,
        "--out",
        args.out,
        "--status-file",
        status_file,
        "--timeout",
        str(args.timeout),
        "--grace",
        str(args.grace),
    ]
    if args.model:
        child += ["--model", args.model]
    if args.agent:
        child += ["--agent", args.agent]
    if args.title:
        child += ["--title", args.title]
    if args.archived:
        child.append("--archived")
    child.append("--")
    child.append(" ".join(args.message))

    err_path = f"{status_file}.err"
    with open(err_path, "ab") as err:
        proc = subprocess.Popen(  # noqa: S603 - argv only, no shell
            child,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=err,
            start_new_session=True,
            close_fds=True,
        )
    print(f"started status-file={status_file} log={log_path} pid={proc.pid}", flush=True)
    return 0


# --------------------------------------------------------------------------- #
# check
# --------------------------------------------------------------------------- #


def run_check(args: argparse.Namespace) -> int:
    project = os.path.abspath(os.path.expanduser(args.dir))
    if not os.path.isdir(project):
        print(f"error=no such folder dir={project}", flush=True)
        return 3
    parts = strip_sep(args.command)
    # One argument is already a command line; several are literal words to quote.
    command = (parts[0] if len(parts) == 1 else shlex.join(parts)).strip()
    if not command:
        print("error=empty command (pass it after --)", flush=True)
        return 3

    started = now()
    try:
        proc = subprocess.Popen(  # noqa: S602 - the caller supplies the command
            command,
            shell=True,
            cwd=project,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            errors="replace",
            start_new_session=True,
        )
    except OSError as exc:
        print(f"error=could-not-start detail={exc}", flush=True)
        return 3

    status = "pass"
    try:
        out, _ = proc.communicate(timeout=args.timeout)
    except subprocess.TimeoutExpired:
        kill_group(proc)
        try:
            out, _ = proc.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            out = ""
        status = "timeout"
    elapsed = now() - started

    text = clean(out or "")
    if args.out:
        write_atomic(os.path.abspath(os.path.expanduser(args.out)), text)
    lines = text.splitlines()
    tail = lines[-args.tail :] if args.tail > 0 else lines
    for line in tail:
        print(line, flush=True)

    code = proc.returncode if proc.returncode is not None else -1
    if status == "timeout":
        print(f"status=timeout exit={code} seconds={elapsed:.1f} cmd={command}", flush=True)
        return 2
    verdict = "pass" if code == 0 else "fail"
    print(f"status={verdict} exit={code} seconds={elapsed:.1f} cmd={command}", flush=True)
    return 0 if code == 0 else 1


# --------------------------------------------------------------------------- #


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="opencode_run.py",
        description="Dispatch one OpenCode turn, or run one acceptance check.",
    )
    sub = parser.add_subparsers(dest="command_name", required=True)

    turn = sub.add_parser("turn", help="one opencode run turn")
    turn.add_argument("--dir", required=True, help="project folder (opencode's $PWD)")
    turn.add_argument("--session", required=True, help="ses_… (continued or created)")
    turn.add_argument("--out", required=True, help="log file to write")
    turn.add_argument("--model", default=None, help=f"provider/model#variant (default {DEFAULT_MODEL})")
    turn.add_argument("--agent", default=None, help="opencode agent name")
    turn.add_argument("--title", default=None, help="session title")
    turn.add_argument("--archived", action="store_true", help="keep the session out of session lists")
    turn.add_argument("--grace", type=float, default=20.0, help="seconds of background-job silence before stopping it")
    turn.add_argument("--timeout", type=float, default=3600.0, help="hard limit in seconds")
    turn.add_argument("--status-file", default=None, help="file that gets the status line when the turn ends")
    turn.add_argument("--detach", action="store_true", help="start the turn in its own session and return at once")
    turn.add_argument("message", nargs="+", help="the brief for opencode")
    turn.set_defaults(func=run_turn)

    check = sub.add_parser("check", help="run an acceptance command")
    check.add_argument("--dir", required=True, help="folder to run the command in")
    check.add_argument("--timeout", type=float, default=900.0, help="hard limit in seconds")
    check.add_argument("--tail", type=int, default=40, help="lines of output to print (0 = all)")
    check.add_argument("--out", default=None, help="save the full output here")
    check.add_argument("command", nargs=argparse.REMAINDER, help="command, after --")
    check.set_defaults(func=run_check)

    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv)
    if args.command_name == "turn" and args.detach:
        return detach(args)
    return args.func(args)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except KeyboardInterrupt:
        sys.exit(4)
    except Exception:  # noqa: BLE001 - a detached child reports here
        traceback.print_exc()
        sys.exit(1)
