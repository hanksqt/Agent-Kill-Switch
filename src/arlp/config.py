"""The configuration files of a gateway and an issuer (Section 4.11).

Section, load and Tls are copied from Agent-Border-Router src/abr/config.py, commit 1e014c5.
Changed: the models, and a key that is there twice is an error. What programs of the lab need is in
arlp.lab.config.
"""

from __future__ import annotations

import re
import ssl
from collections.abc import Iterator
from contextlib import contextmanager
from ipaddress import IPv4Address
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Discriminator,
    Field,
    FilePath,
    PlainValidator,
    Tag,
    ValidationError,
    ValidationInfo,
    field_validator,
)

from arlp import in_the_lab
from arlp.crypto import pki
from arlp.crypto.keys import load_public
from arlp.names import check_name

ARLP_PORT = 61180


def load[T: Section](file: Path, kind: type[T]) -> T:
    """Raises OSError if it cannot be read, and ValueError with a line for each problem."""
    problems: list[str] = []
    try:
        loader = _Loader(file.read_text())
        problems = loader.twice
        config = kind.model_validate(loader.get_single_data())
    except OSError:
        raise
    except ValidationError as error:
        problems += _problems(error)
    except Exception as error:  # PyYAML has many of them, for example an IndexError for !!int ''
        problems.append(f"cannot be read as YAML: {error}")
    if problems:
        raise ValueError("\n  ".join([f"{file}:", *problems]))
    return config


class _Loader(yaml.SafeLoader):
    """Notes every key that is there twice, because the second one replaces the first."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.twice: list[str] = []

    def compose_mapping_node(self, anchor: Any) -> yaml.MappingNode:
        node = super().compose_mapping_node(anchor)
        seen = set()
        for key, _ in node.value:
            if isinstance(key, yaml.ScalarNode):
                if key.value in seen:
                    line = key.start_mark.line + 1
                    self.twice.append(f"line {line}: the key {key.value!r} is there twice")
                seen.add(key.value)
        return node


def _problems(error: ValidationError) -> list[str]:
    return [
        ": ".join(filter(None, [".".join(map(str, found["loc"])), found["msg"]])).replace(
            "Value error, ", ""
        )
        for found in error.errors()
    ]


# Host, port and path. No user, no query, no fragment, and nothing that has to be escaped first
_URL = re.compile(r"https://([^/:]+)(?::([0-9]+))?(?:/[!-\"$->@-~]*)?")


def _https_url(text: str) -> str:
    url = _URL.fullmatch(text)
    if not url or not 1 <= int(url[2] or 443) <= 65535:
        raise ValueError("expected a URL like https://tools-hq.corp.example:9443/mcp")
    check_name(url[1])
    return text


def _metadata_url(text: str) -> str:
    """Without TLS only on the same machine, where nobody can stand in between."""
    _https_url(re.sub(r"\Ahttp://127\.0\.0\.1(?=[:/])", "https://localhost", text))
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
type MetadataUrl = Annotated[str, AfterValidator(_metadata_url)]
type RouteName = Annotated[str, Field(pattern=r"^[a-z0-9-]+(/[a-z0-9-]+)*$")]
# With the discriminator, a wrong value is one problem and not one for each side of the choice
type Subjects = Annotated[
    Annotated[Literal["agents"], Tag("agents")] | Annotated[dict[Claim, Claim], Tag("map")],
    Discriminator(lambda value: "map" if isinstance(value, dict) else "agents"),
]


@contextmanager
def _named(file: Path) -> Iterator[None]:
    """OpenSSL does not say which file it could not use."""
    try:
        yield
    except OSError as error:
        raise ValueError(f"{file}, its key or its CA: {error}") from None


class Section(BaseModel):
    """Checks that need two keys belong to the later one. A check of the whole section would only
    run when everything else is right, and then not all problems would come in one message."""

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
    margin_ms: Milliseconds = Field(default=500, validate_default=True)
    start_limit_ms: Milliseconds = 1_000
    report_ms: Milliseconds = 5_000

    @field_validator("margin_ms")
    @classmethod
    def _can_work(cls, margin: int, info: ValidationInfo) -> int:
        lease, interval = info.data.get("lease_ms"), info.data.get("interval_ms")
        if lease and interval and lease <= interval + margin:
            raise ValueError(
                "lease_ms must be more than interval_ms and margin_ms together, "
                "or gateways open and close all the time"
            )
        return margin


class Tokens(Section):
    issuer: Claim
    key: PublicKey


class Route(Section):
    url: HttpsUrl
    kind: Literal["mcp", "a2a"]


class Transmitter(Section):
    """Who may send events to an issuer (Section 3.22)."""

    issuer: Claim
    audience: Claim  # also when the transmitter has picked it
    key: PublicKey | None = None
    metadata: MetadataUrl | None = Field(default=None, validate_default=True)  # leads to the keys
    subjects: Subjects  # the names of agents, or a map from other IDs to them

    @field_validator("metadata")
    @classmethod
    def _one_way_to_the_keys(cls, metadata: str | None, info: ValidationInfo) -> str | None:
        if "key" in info.data and (info.data["key"] is None) == (metadata is None):
            raise ValueError("needs either key or metadata")
        return metadata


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
