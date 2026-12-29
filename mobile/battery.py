import subprocess

UNAVAILABLE = "Termux:API non disponible"


def _run(args):

    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=5,
        )

    except (OSError, subprocess.SubprocessError):
        return None

    output = (result.stdout or "").strip()

    if result.returncode != 0 or not output:
        return None

    return output


def battery():

    output = _run(["termux-battery-status"])

    return output if output is not None else UNAVAILABLE
