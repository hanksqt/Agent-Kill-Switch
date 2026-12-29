"""The configuration files of a gateway and an issuer (Section 4.11).

Section, load and Tls are copied from Agent-Border-Router src/abr/config.py, commit 1e014c5.
Changed: the models, a key that is there twice is an error, and a value can have two problems at
once. What programs of the lab need is in arlp.lab.config.
"""

from __future__ import annotations

import re
import ssl
from collections import Counter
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
    ValidatorFunctionWrapHandler,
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


# Host, port and the letters of a path (RFC 3986, Section 3.3). No user, no query, no fragment
_URL = re.compile(
    r"https://([^/:]+)(?::([0-9]+))?(?:/(?:[A-Za-z0-9._~!$&'()*+,;=:@/-]|%[0-9A-Fa-f]{2})*)?"
)


def _https_url(text: str) -> str:
    url = _URL.fullmatch(text)
    if not url or not 1 <= int(url[2] or 443) <= 65535:
        raise ValueError("expected a URL like https://tools-hq.corp.example:9443/mcp")
    check_name(url[1])
    return text


def _metadata_url(text: str) -> str:
    """Without TLS only on the same machine, where nobody can stand in between."""
    try:
        _https_url(re.sub(r"\Ahttp://127\.0\.0\.1(?=[:/])", "https://localhost", text))
    except ValueError:
        raise ValueError(
            "expected an https URL with a name, or http://127.0.0.1:8180/... on this machine"
        ) from None
    return text


def _public_key(value: object) -> Ed25519PublicKey:
    return load_public(str(value))


def _path(value: object) -> Path:
    if not isinstance(value, str | Path) or str(value) == "" or "\0" in str(value):
        raise ValueError(f"not a path: {value!r}")
    return Path(value)


type NewPath = Annotated[Path, PlainValidator(_path)]  # of a file that may not exist yet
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


type Check = ValidatorFunctionWrapHandler


class Section(BaseModel):
    """A check that needs two keys belongs to the later one and ends with _checked. A check of the
    whole section would only run when everything else is right."""

    model_config = ConfigDict(extra="forbid", frozen=True)


def _checked(value: Any, check: Check, others: list[str]) -> Any:
    """The value after its own check. Problems that another key shows are told together with its own
    ones, or an operator would only see it at the next start."""
    problems: list[tuple[tuple[int | str, ...], str]] = [((), text) for text in others]
    try:
        checked = check(value)
    except ValidationError as error:
        problems += [(found["loc"], found["msg"]) for found in error.errors()]
    if problems:
        raise ValidationError.from_exception_data(
            "",
            [
                {"type": "value_error", "loc": loc, "input": value, "ctx": {"error": text}}
                for loc, text in problems
            ],
        )
    return checked


def _lists(name: str | None, value: Any) -> bool:
    """Whether a map that nobody has checked yet has this name. A name that is wrong is None."""
    return name is not None and isinstance(value, dict) and name in value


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

    @field_validator("margin_ms", mode="wrap")
    @classmethod
    def _can_work(cls, margin: Any, check: Check, info: ValidationInfo) -> Any:
        lease, interval = info.data.get("lease_ms"), info.data.get("interval_ms", 1)
        try:
            least = interval + check(margin)
        except ValidationError:
            least = interval + 1  # as for the interval, the best that a wrong one could be
        text = (
            "lease_ms must be more than interval_ms and margin_ms together, "
            "or gateways open and close all the time"
        )
        return _checked(margin, check, [text] if lease and lease <= least else [])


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

    @field_validator("metadata", mode="wrap")
    @classmethod
    def _one_way_to_the_keys(cls, metadata: Any, check: Check, info: ValidationInfo) -> Any:
        no_key = info.data.get("key", "wrong") is None
        text = "needs either key or metadata"
        return _checked(metadata, check, [text] if no_key == (metadata is None) else [])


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
    admin_socket: NewPath = Path("/run/arlp/admin.sock")
    log: NewPath = Path("/var/log/arlp/events.jsonl")
    lab: dict[str, Any] | None = None  # arlp.lab.switches knows what is in there

    @field_validator("issuers", mode="wrap")
    @classmethod
    def _each_with_its_own_key(cls, issuers: Any, check: Check) -> Any:
        """Whoever has the key of two issuers can lift the stops of both."""
        names: dict[str, list[str]] = {}
        for name, key in issuers.items() if isinstance(issuers, dict) else ():
            if key is not None:
                names.setdefault(str(key), []).append(str(name))
        same = [" and ".join(both) for both in names.values() if len(both) > 1]
        return _checked(issuers, check, [f"{both} have the same key" for both in same])

    @field_validator("neighbors", mode="wrap")
    @classmethod
    def _only_others(cls, neighbors: Any, check: Check, info: ValidationInfo) -> Any:
        own = info.data.get("name")
        text = f"{own} is this node itself"
        return _checked(neighbors, check, [text] if _lists(own, neighbors) else [])

    @field_validator("lab", mode="wrap")
    @classmethod
    def _only_in_the_lab(cls, lab: Any, check: Check) -> Any:
        text = "lab switches need ARLP_LAB=1 in the environment"
        return _checked(lab, check, [] if lab is None or in_the_lab() else [text])


class GatewayConfig(NodeConfig):
    tokens: Tokens
    routes: dict[RouteName, Route] = {}

    @field_validator("issuers", mode="wrap")
    @classmethod
    def _not_itself(cls, issuers: Any, check: Check, info: ValidationInfo) -> Any:
        own = info.data.get("name")
        text = f"{own} is this gateway itself"
        return _checked(issuers, check, [text] if _lists(own, issuers) else [])


class IssuerConfig(NodeConfig):
    state: NewPath = Path("/var/lib/arlp")
    signals: tuple[Transmitter, ...] = ()
    readers: tuple[Name, ...] = ()

    @field_validator("signals", mode="wrap")
    @classmethod
    def _each_only_once(cls, signals: Any, check: Check) -> Any:
        """An event only says who has sent it, and that has to lead to one audience and one key."""
        listed = signals if isinstance(signals, list) else []
        names = [one.get("issuer") for one in listed if isinstance(one, dict)]
        counts = Counter(name for name in names if isinstance(name, str))
        twice = [f"{name} is there twice" for name, count in counts.items() if count > 1]
        return _checked(signals, check, twice)

    @field_validator("issuers", mode="wrap")
    @classmethod
    def _with_itself(cls, issuers: Any, check: Check, info: ValidationInfo) -> Any:
        own = info.data.get("name")
        missing = own and isinstance(issuers, dict) and own not in issuers
        return _checked(issuers, check, [f"the key of {own} itself is missing"] if missing else [])
