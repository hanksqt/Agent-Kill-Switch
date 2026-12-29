"""The arlp command (Section 4.12).

The way errors are printed is copied from Agent-Border-Router src/abr/cli.py, commit 1e014c5.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated

import typer

from arlp.crypto import keys

app = typer.Typer(
    help="A kill switch for AI agents that says when it is done.",
    no_args_is_help=True,
    add_completion=False,
    pretty_exceptions_enable=False,  # they can print local variables, and those can be keys
)
key = typer.Typer(help="Ed25519 signing keys.", no_args_is_help=True)
app.add_typer(key, name="key")


@contextmanager
def _one_line_errors() -> Iterator[None]:
    """What an operator can get wrong ends in one line and not in a traceback."""
    try:
        yield
    except (OSError, ValueError) as error:
        typer.echo(f"error: {error}", err=True)
        raise typer.Exit(1) from None


@key.command("new")
def key_new(file: Annotated[Path, typer.Argument(help="Where to write the private key.")]) -> None:
    """Create a signing key and print its public key, for the configuration of the others."""
    private = keys.new_key()
    with _one_line_errors():
        if sys.stdout is None:  # the shell has closed it, and nothing would complain
            raise OSError("there is no output for the public key")
        keys.save_private(file, private)
        try:
            typer.echo(keys.public_hex(private))
        except OSError:
            file.unlink()  # nobody has seen its public key, and the next try needs the name
            raise
