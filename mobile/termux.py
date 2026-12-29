import os

def is_termux():

    return (
        "TERMUX_VERSION" in os.environ
        or "com.termux" in os.environ.get(
            "PREFIX",
            ""
        )
    )
