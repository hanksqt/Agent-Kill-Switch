"""The configuration files of a gateway and an issuer (Section 4.11).

Section, load and Tls are copied from Agent-Border-Router src/abr/config.py, commit 1e014c5.
Changed: the models. What programs of the lab need is in arlp.lab.config.
"""

from __future__ import annotations

import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from ipaddress import IPv4Address
from pathlib import Path
from typing import Annotated, Any, Literal, Self
from urllib.parse import urlsplit

import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    FilePath,
    PlainValidator,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)

from arlp import in_the_lab
from arlp.crypto import pki
from arlp.crypto.keys import load_public
from arlp.names import check_name

ARLP_PORT = 61180


def load[T: Section](file: Path, kind: type[T]) -> T:
    """Raises OSError if it cannot be read, and ValueError with a line for each problem."""
    try:
        return kind.model_validate(yaml.safe_load(file.read_text()))
    except ValidationError as error:
        problems = _problems(error)
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        problems = [str(error)]
    raise ValueError("\n  ".join([f"{file}:", *problems]))


def _problems(error: ValidationError) -> list[str]:
    return [
        ": ".join(filter(None, [".".join(map(str, found["loc"])), found["msg"]])).replace(
            "Value error, ", ""
        )
        for found in error.errors()
    ]


def _https_url(text: str) -> str:
    url = urlsplit(text)
    # geturl() is something else when urlsplit has dropped a line break or an empty query
    odd = url.geturl() != text or url.username is not None or url.query or url.fragment
    if odd or url.scheme != "https" or url.port == 0:
        raise ValueError("expected a URL like https://tools-hq.corp.example:9443/mcp")
    check_name(url.hostname or "")
    return text


def _public_key(value: object) -> Ed25519PublicKey:
    return load_public(str(value))


type Name = Annotated[str, AfterValidator(check_name)]
type Address = Annotated[IPv4Address, BeforeValidator(str)]  # or 10 would be 0.0.0.10
type Port = Annotated[int, Field(strict=True, ge=1, le=65535)]
type Milliseconds = Annotated[int, Field(strict=True, ge=1, le=2**32 - 1)]
type PublicKey = Annotated[Ed25519PublicKey, PlainValidator(_public_key)]
type Claim = Annotated[str, Field(pattern=r"^[!-~]{1,255}$")]  # compared octet by octet (3.2)
type HttpsUrl = Annotated[str, AfterValidator(_https_url)]
type RouteName = Annotated[str, Field(pattern=r"^[a-z0-9-]+(/[a-z0-9-]+)*$")]


@contextmanager
def _named(file: Path) -> Iterator[None]:
    """An SSLError does not say which file it is about."""
    try:
        yield
    except ssl.SSLError as error:
        raise ValueError(f"{file}, its key or its CA: {error}") from None


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Tls(Section):
    certificate: FilePath
    key: FilePath
    ca: FilePath

    def server(self, alpn: str, *, client_required: bool = True) -> ssl.SSLContext:
        with _named(self.certificate):
            return pki.server_context(
                self.certificate, self.key, self.ca, alpn, client_required=client_required
            )

    def client(self, alpn: str) -> ssl.SSLContext:
        with _named(self.certificate):
            return pki.client_context(self.certificate, self.key, self.ca, alpn)


class Arlp(Section):
    address: Address  # outgoing connections use it too
    port: Port = ARLP_PORT


class Https(Section):
    address: Address
    port: Port = 8443


class Timers(Section):
    """The ones of Section 3.14 that can be changed. All nodes of a network need the same."""

    lease_ms: Milliseconds = 10_000
    interval_ms: Milliseconds = 2_000
    margin_ms: Milliseconds = 500
    start_limit_ms: Milliseconds = 1_000
    report_ms: Milliseconds = 5_000

    @model_validator(mode="after")
    def _can_work(self) -> Self:
        if self.lease_ms <= self.interval_ms + self.margin_ms:
            raise ValueError(
                "lease_ms must be more than interval_ms and margin_ms together, "
                "or gateways open and close all the time"
            )
        return self


class Tokens(Section):
    issuer: Claim
    key: PublicKey


class Route(Section):
    url: HttpsUrl
    kind: Literal["mcp", "a2a"]


class Transmitter(Section):
    """Who may send events to an issuer (Section 3.22)."""

    issuer: Claim
    audience: Claim
    key: PublicKey | None = None
    metadata: HttpsUrl | None = None  # says where the keys are
    subjects: Literal["agents"] | dict[Claim, Claim]  # or a map from their IDs to agents

    @model_validator(mode="after")
    def _one_way_to_the_keys(self) -> Self:
        if (self.key is None) == (self.metadata is None):
            raise ValueError("needs either key or metadata")
        return self


class NodeConfig(Section):
    """What every node of the ARLP network has."""

    name: Name
    tls: Tls
    arlp: Arlp
    https: Https
    signing_key: FilePath
    issuers: dict[Name, PublicKey] = Field(min_length=1)
    neighbors: dict[Name, Address]
    timers: Timers = Timers()
    names: dict[Name, Address] = {}
    admin_socket: Path = Path("/run/arlp/admin.sock")
    log: Path = Path("/var/log/arlp/events.jsonl")
    lab: dict[str, Any] | None = None  # arlp.lab.switches knows what is in there

    # Checked field by field, because a check of the whole model would only run when everything
    # else is right, and then not all problems would come in one message.
    @field_validator("neighbors")
    @classmethod
    def _only_others(cls, neighbors: dict[str, Any], info: ValidationInfo) -> dict[str, Any]:
        if info.data.get("name") in neighbors:
            raise ValueError(f"{info.data['name']} is this node itself")
        return neighbors

    @field_validator("lab")
    @classmethod
    def _only_in_the_lab(cls, lab: dict[str, Any] | None) -> dict[str, Any] | None:
        if lab is not None and not in_the_lab():
            raise ValueError("lab switches need ARLP_LAB=1 in the environment")
        return lab


class GatewayConfig(NodeConfig):
    tokens: Tokens
    routes: dict[RouteName, Route] = {}

    @field_validator("issuers")
    @classmethod
    def _not_itself(cls, issuers: dict[str, Any], info: ValidationInfo) -> dict[str, Any]:
        if info.data.get("name") in issuers:
            raise ValueError(f"{info.data['name']} is this gateway itself")
        return issuers


class IssuerConfig(NodeConfig):
    state: Path = Path("/var/lib/arlp")
    signals: tuple[Transmitter, ...] = ()
    readers: tuple[Name, ...] = ()

    @field_validator("issuers")
    @classmethod
    def _with_itself(cls, issuers: dict[str, Any], info: ValidationInfo) -> dict[str, Any]:
        if "name" in info.data and info.data["name"] not in issuers:
            raise ValueError(f"the key of {info.data['name']} itself is missing")
        return issuers
