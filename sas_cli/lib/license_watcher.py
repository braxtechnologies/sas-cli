"""Drive the licence watcher binary.

sas-cli never speaks CH-3 (see the design doc §2): redeeming a claim needs the
instance private key, the watcher holds it for the life of the appliance, and a
second component that could mint an instance identity is a second component that
could leak one. So this module builds an argument list, runs one child process,
and turns its exit code into something an operator can act on.
"""
import subprocess
from dataclasses import dataclass

WATCHER_BINARY = "/usr/local/bin/license-checker"

# The systemd unit installed by install-license-watcher. Enabled but not
# started at install time (see that role's tasks/main.yml): on `init` a
# reboot follows immediately, so it starts there; on the "activate later"
# flow (`sas-cli license --action=activate` on an already-running
# appliance) nothing else ever starts it. start_service() below closes that
# gap for the latter path.
SERVICE_UNIT = "sas-license-watcher"

# Seconds. `systemctl start` on a simple-type unit returns once the process
# has forked, not once it's done anything -- this is generous headroom for a
# wedged systemd, not for the watcher's own startup work.
SERVICE_START_TIMEOUT_SECONDS = 30

# Seconds. Activation is one HTTPS request with the watcher's own retries around
# it; a minute is generous. Without a timeout a wedged network turns `sas-cli
# init` into a process that never returns and cannot be explained.
TIMEOUT_SECONDS = 60

# A sas-cli-side signal, not one of the watcher's own exit codes (see the
# CH-3 contract: 0/1/2/5/6/7/8/9). A `subprocess.run(timeout=...)` expiry
# kills the watcher wherever it had gotten to in its own exchange with the
# licence server -- unlike exit 9, it does NOT mean the claim was never sent.
# It must never be treated as, or reported as, exit 9's "safe to retry".
TIMEOUT_OUTCOME_UNKNOWN = -1


class WatcherNotInstalled(Exception):
    """The binary is absent. The deployment role did not run, or ran wrong."""


@dataclass(frozen=True)
class WatcherResult:
    exit_code: int
    stdout: str
    stderr: str

    @property
    def ok(self) -> bool:
        return self.exit_code == 0


def run_watcher(args: list[str], binary: str = WATCHER_BINARY) -> WatcherResult:
    try:
        completed = subprocess.run(
            [binary, *args],
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except OSError as exc:
        # Covers a missing binary (FileNotFoundError) and one that exists but
        # cannot be run (PermissionError, and friends) -- both mean the
        # deployment role did not run, or ran wrong, and neither is an exit
        # code the caller can interpret.
        raise WatcherNotInstalled(
            f"{binary} is not installed or not runnable on this appliance: {exc}"
        ) from exc
    except subprocess.TimeoutExpired:
        return WatcherResult(
            TIMEOUT_OUTCOME_UNKNOWN, "",
            f"{binary} did not answer within {TIMEOUT_SECONDS}s"
        )

    return WatcherResult(completed.returncode, completed.stdout, completed.stderr)


def activate(claim: str, domain: str, force: bool = False,
             binary: str = WATCHER_BINARY) -> WatcherResult:
    args = ["activate", claim, domain]
    if force:
        args.append("--force")
    return run_watcher(args, binary=binary)


def status(binary: str = WATCHER_BINARY) -> WatcherResult:
    return run_watcher(["status"], binary=binary)


def start_service(unit: str = SERVICE_UNIT) -> tuple[bool, str]:
    """Start the license watcher's systemd unit.

    Call this only after a successful activation on a path with no reboot
    coming (the `license` command's interactive/scripted use, not `init` --
    see SERVICE_UNIT's comment). A failure to start must never be treated as
    a failed activation: the activation itself already succeeded against the
    license server, and re-running it would consume another claim. Callers
    must report a False result to the operator (so the unit can be started
    by hand) without aborting.
    """
    try:
        completed = subprocess.run(
            ["systemctl", "start", unit],
            capture_output=True,
            text=True,
            timeout=SERVICE_START_TIMEOUT_SECONDS,
            check=False,
        )
    except OSError as exc:
        return False, str(exc)
    except subprocess.TimeoutExpired:
        return False, f"systemctl did not answer within {SERVICE_START_TIMEOUT_SECONDS}s"

    if completed.returncode != 0:
        detail = completed.stderr.strip() or f"systemctl exited {completed.returncode}"
        return False, detail

    return True, ""


# The watcher's documented exit codes (sas-license-watcher main.py @ 3dc1b8b).
# Severity picks the notifier method; the message says what to do next, because
# an exit code an operator cannot act on is a number on a screen.
_CODES: dict[int, tuple[str, str]] = {
    0: ("info", "License activated."),
    1: ("error", "The watcher has no usable configuration at /etc/sas/watcher.conf. "
                 "This appliance was not fully deployed; re-run the installation."),
    2: ("error", "sas-cli invoked the watcher incorrectly. This is a defect in sas-cli."),
    3: ("warning", "This appliance is not activated yet. Run `sas-cli license "
                   "--action=activate` to supply a license."),
    4: ("error", "The watcher's entitlement cache is unreadable. This appliance was "
                 "activated but its local state is corrupt or missing permissions; "
                 "re-activate with --force or restore /var/lib/sas from backup."),
    5: ("warning", "This appliance is already activated. Re-activating replaces the "
                   "existing binding; pass --force if that is what you want."),
    6: ("error", "The first entitlement token was refused. This is a trust-anchor or "
                 "clock problem on this appliance, not a problem with the license."),
    7: ("error", "The license claim cannot be used by this appliance."),
    8: ("error", "The license server refused this activation."),
    9: ("error", "The license server could not be reached. Nothing was activated and "
                 "no claim was consumed, so it is safe to try again."),
    TIMEOUT_OUTCOME_UNKNOWN: (
        "error",
        "sas-cli's own timeout elapsed while waiting for the watcher. The outcome is "
        "unknown -- the claim may or may not already have been consumed by the license "
        "server. Do not retry blindly; run `sas-cli license --action=status` to find "
        "out what happened before doing anything else.",
    ),
}


def describe(result: WatcherResult) -> tuple[str, str]:
    severity, message = _CODES.get(
        result.exit_code,
        ("error", f"The watcher exited with an unrecognised code {result.exit_code}. "
                  f"This sas-cli is likely older than the watcher installed here."),
    )
    # The watcher's own stderr carries the facts a support ticket is answered
    # from -- the machine code and the request_id on exit 8, the claim's specific
    # complaint on 7. Summarising them away loses the only identifying detail.
    detail = result.stderr.strip()
    if detail and not result.ok:
        message = f"{message}\n{detail}"
    return severity, message
