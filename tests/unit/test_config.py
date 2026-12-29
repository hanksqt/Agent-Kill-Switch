"""The configuration files (Section 4.11): every key, and every way to get one wrong.

The shape and a few cases are from Agent-Border-Router tests/unit/test_config.py, commit 1e014c5.
The models are others.
"""

import copy
import ssl
from ipaddress import IPv4Address
from pathlib import Path

import pytest
import yaml

from arlp.config import GatewayConfig, IssuerConfig, load
from arlp.crypto.keys import private_from_seed, public_hex
from arlp.crypto.pki import create_ca, issue_leaf

SOC1, SOC2, GW1 = (public_hex(private_from_seed(bytes([n]) * 32)) for n in (0x01, 0x02, 0x11))

# What must be there, and nothing else
GATEWAY = f"""
name: gw1.corp.example
tls: {{certificate: DIR/cert.pem, key: DIR/key.pem, ca: DIR/ca.pem}}
arlp: {{address: 10.1.1.2}}
https: {{address: 10.1.1.2}}
signing_key: DIR/signing.key
issuers: {{soc1.corp.example: "{SOC1}", soc2.corp.example: "{SOC2}"}}
neighbors: {{soc1.corp.example: 10.1.11.2, gw2.corp.example: 10.1.2.2}}
tokens: {{issuer: "https://sts.corp.example", key: "{GW1}"}}
"""

ISSUER = f"""
name: soc1.corp.example
tls: {{certificate: DIR/cert.pem, key: DIR/key.pem, ca: DIR/ca.pem}}
arlp: {{address: 10.1.11.2}}
https: {{address: 10.1.11.2}}
signing_key: DIR/signing.key
issuers: {{soc1.corp.example: "{SOC1}", soc2.corp.example: "{SOC2}"}}
neighbors: {{gw1.corp.example: 10.1.1.2}}
"""

SOAR = {"issuer": "https://soar.corp.example", "audience": "soc1", "key": GW1, "subjects": "agents"}


@pytest.fixture(autouse=True)
def no_lab(monkeypatch):
    monkeypatch.delenv("ARLP_LAB", raising=False)


@pytest.fixture
def folder(tmp_path):
    for name in ("cert.pem", "key.pem", "ca.pem", "signing.key"):
        (tmp_path / name).touch()
    return tmp_path


@pytest.fixture
def read(folder):
    """Reads a file with these changes. A path is a tuple or one key, None takes the key out."""

    def read(changes=None, text=GATEWAY):
        tree = yaml.safe_load(text.replace("DIR", str(folder)))
        for path, value in (changes or {}).items():
            *way, last = path if isinstance(path, tuple) else (path,)
            node = tree
            for part in way:
                node = node.setdefault(part, {})
            if value is None:
                del node[last]
            else:
                node[last] = copy.deepcopy(value)
        file = folder / "arlp.yaml"
        file.write_text(yaml.safe_dump(tree))
        return load(file, IssuerConfig if text is ISSUER else GatewayConfig)

    return read


def problems(error):
    """The lines after the name of the file."""
    return [line.strip() for line in str(error.value).splitlines()[1:]]


def test_the_defaults(read, folder):
    config = read()
    assert config.name == "gw1.corp.example"
    assert (config.arlp.address, config.arlp.port) == (IPv4Address("10.1.1.2"), 61180)
    assert (config.https.address, config.https.port) == (IPv4Address("10.1.1.2"), 8443)
    assert config.tls.certificate == folder / "cert.pem"
    assert config.signing_key == folder / "signing.key"
    timers = config.timers
    assert (timers.lease_ms, timers.interval_ms, timers.margin_ms) == (10_000, 2_000, 500)
    assert (timers.start_limit_ms, timers.report_ms) == (1_000, 5_000)
    assert (config.names, config.routes, config.lab) == ({}, {}, None)
    assert config.admin_socket == Path("/run/arlp/admin.sock")
    assert config.log == Path("/var/log/arlp/events.jsonl")
    config = read(text=ISSUER)
    assert (config.state, config.signals, config.readers) == (Path("/var/lib/arlp"), (), ())


def test_names_go_with_their_keys_and_addresses(read):
    config = read()
    keys = {name: key.public_bytes_raw().hex() for name, key in config.issuers.items()}
    assert keys == {"soc1.corp.example": SOC1, "soc2.corp.example": SOC2}
    assert config.neighbors == {
        "soc1.corp.example": IPv4Address("10.1.11.2"),
        "gw2.corp.example": IPv4Address("10.1.2.2"),
    }
    assert config.tokens.issuer == "https://sts.corp.example"
    assert config.tokens.key.public_bytes_raw().hex() == GW1


def test_every_other_key_of_a_gateway(read, monkeypatch):
    monkeypatch.setenv("ARLP_LAB", "1")
    config = read(
        {
            ("arlp", "port"): 1,
            ("https", "port"): 65535,
            "timers": {
                "lease_ms": 5000,
                "interval_ms": 1000,
                "margin_ms": 200,
                "start_limit_ms": 300,
                "report_ms": 400,
            },
            "names": {"tools-hq.corp.example": "10.1.21.2"},
            "routes": {
                "mcp/hq": {"url": "https://tools-hq.corp.example:9443/mcp", "kind": "mcp"},
                "a2a/worker": {"url": "https://worker.corp.example:9443/", "kind": "a2a"},
            },
            "admin_socket": "admin.sock",
            "log": "events.jsonl",
            "lab": {"mode": "poll"},
        }
    )
    assert (config.arlp.port, config.https.port) == (1, 65535)
    assert config.timers.model_dump() == {
        "lease_ms": 5000,
        "interval_ms": 1000,
        "margin_ms": 200,
        "start_limit_ms": 300,
        "report_ms": 400,
    }
    assert config.names == {"tools-hq.corp.example": IPv4Address("10.1.21.2")}
    assert config.routes["mcp/hq"].url == "https://tools-hq.corp.example:9443/mcp"
    assert (config.routes["mcp/hq"].kind, config.routes["a2a/worker"].kind) == ("mcp", "a2a")
    assert (config.admin_socket, config.log) == (Path("admin.sock"), Path("events.jsonl"))
    assert config.lab == {"mode": "poll"}


def test_every_other_key_of_an_issuer(read):
    keycloak = {
        "issuer": "https://localhost:8443/realms/corp",
        "audience": "https://soc1.corp.example",
        "metadata": "https://localhost:8443/realms/corp/.well-known/ssf-configuration",
        "subjects": {"5f0c0f5e-0000-4000-8000-000000000001": "triage"},
    }
    config = read(
        {"state": "state", "signals": [SOAR, keycloak], "readers": ["soar.corp.example"]}, ISSUER
    )
    assert (config.state, config.readers) == (Path("state"), ("soar.corp.example",))
    soar, keycloak = config.signals
    assert (soar.issuer, soar.audience) == ("https://soar.corp.example", "soc1")
    assert (soar.subjects, soar.metadata) == ("agents", None)
    assert soar.key.public_bytes_raw().hex() == GW1
    assert keycloak.key is None
    assert keycloak.metadata.endswith("/.well-known/ssf-configuration")
    assert keycloak.subjects == {"5f0c0f5e-0000-4000-8000-000000000001": "triage"}


@pytest.mark.parametrize(
    "path",
    [
        "holdtime",
        ("tls", "password"),
        ("arlp", "adress"),
        ("https", "host"),
        ("timers", "lease"),
        ("tokens", "keys"),
        "state",  # only issuers have it
    ],
)
def test_an_unknown_key(read, path):
    with pytest.raises(ValueError) as error:
        read({path: 1})
    name = ".".join(path) if isinstance(path, tuple) else path
    assert problems(error) == [f"{name}: Extra inputs are not permitted"]


@pytest.mark.parametrize(
    "path",
    [
        "name",
        "tls",
        ("tls", "certificate"),
        ("tls", "key"),
        ("tls", "ca"),
        "arlp",
        ("arlp", "address"),
        "https",
        ("https", "address"),
        "signing_key",
        "issuers",
        "neighbors",
        "tokens",
        ("tokens", "issuer"),
        ("tokens", "key"),
    ],
)
def test_a_missing_key(read, path):
    with pytest.raises(ValueError) as error:
        read({path: None})
    name = ".".join(path) if isinstance(path, tuple) else path
    assert problems(error) == [f"{name}: Field required"]


@pytest.mark.parametrize(
    "path", [("tls", "certificate"), ("tls", "key"), ("tls", "ca"), "signing_key"]
)
def test_a_missing_file(read, path):
    with pytest.raises(ValueError) as error:
        read({path: "/nowhere"})
    name = ".".join(path) if isinstance(path, tuple) else path
    assert problems(error) == [f"{name}: Path does not point to a file"]


@pytest.mark.parametrize(
    ("path", "value"),
    [
        ("name", "GW1.corp.example"),
        ("name", 5),
        (("arlp", "address"), "gw1.corp.example"),
        (("arlp", "address"), "2001:db8::1"),
        (("arlp", "address"), 10),  # Python would make 0.0.0.10 of it
        (("arlp", "port"), 0),
        (("arlp", "port"), 65536),
        (("arlp", "port"), True),
        (("https", "port"), "https"),
        (("issuers", "soc3_corp"), SOC1),
        (("issuers", "soc3.corp.example"), "8a88"),
        (("neighbors", "GW2"), "10.1.2.2"),
        (("neighbors", "gw3.corp.example"), "10.1.3"),
        (("names", "*.corp.example"), "10.1.3.2"),
        (("tokens", "issuer"), "with space"),
        (("tokens", "issuer"), ""),
        (("tokens", "key"), SOC1.upper()),
        (("timers", "lease_ms"), 0),
        (("timers", "margin_ms"), -1),
        (("timers", "report_ms"), "5s"),
        (("routes", "/mcp/hq"), {"url": "https://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp//hq"), {"url": "https://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp/../hq"), {"url": "https://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp", "kind": "http"}),
        (("routes", "mcp"), {"url": "http://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://10.1.21.2/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://me:secret@a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp?x=1", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp#x", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example:0/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example:99999/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example\n/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://", "kind": "mcp"}),
    ],
)
def test_a_wrong_value_is_named(read, path, value):
    with pytest.raises(ValueError) as error:
        read({path: value})
    [line] = problems(error)
    name = ".".join(path) if isinstance(path, tuple) else path
    assert line.startswith(name)


@pytest.mark.parametrize(
    "change",
    [
        {"key": None},
        {"metadata": "https://soar.corp.example/x"},  # and the key as well
        {"subjects": "everybody"},
        {"subjects": {"with space": "triage"}},
        {"audience": ""},
    ],
)
def test_a_transmitter_needs_one_way_to_its_keys_and_known_subjects(read, change):
    broken = {key: value for key, value in (SOAR | change).items() if value is not None}
    with pytest.raises(ValueError, match=r"signals\.0"):
        read({"signals": [broken]}, ISSUER)


def test_a_node_is_not_its_own_neighbor(read):
    with pytest.raises(ValueError) as error:
        read({("neighbors", "gw1.corp.example"): "10.1.1.2"})
    assert problems(error) == ["neighbors: gw1.corp.example is this node itself"]


def test_an_issuer_is_one_of_the_issuers_and_a_gateway_is_not(read):
    with pytest.raises(ValueError) as error:
        read({("issuers", "gw1.corp.example"): GW1})
    assert problems(error) == ["issuers: gw1.corp.example is this gateway itself"]
    with pytest.raises(ValueError) as error:
        read({("issuers", "soc1.corp.example"): None}, ISSUER)
    assert problems(error) == ["issuers: the key of soc1.corp.example itself is missing"]


def test_without_any_issuer_nothing_would_ever_open(read):
    with pytest.raises(ValueError, match="issuers: "):
        read({"issuers": {}})


def test_a_lease_has_to_be_longer_than_the_interval_and_the_margin(read):
    with pytest.raises(ValueError) as error:
        read({"timers": {"lease_ms": 2500}})
    assert problems(error) == [
        "timers: lease_ms must be more than interval_ms and margin_ms together, "
        "or gateways open and close all the time"
    ]
    assert read({"timers": {"lease_ms": 2501}}).timers.lease_ms == 2501


@pytest.mark.parametrize("value", [None, "", "0", "yes"])
def test_lab_switches_need_the_lab(read, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("ARLP_LAB", value)
    with pytest.raises(ValueError) as error:
        read({"lab": {"mode": "push"}})
    assert problems(error) == ["lab: lab switches need ARLP_LAB=1 in the environment"]


def test_all_problems_come_in_one_message(read):
    with pytest.raises(ValueError) as error:
        read(
            {
                "name": None,
                "color": "red",
                ("arlp", "port"): 0,
                ("timers", "lease_ms"): 1,
                ("neighbors", "GW9"): "10.1.9.2",
                "lab": {},
            }
        )
    assert str(error.value).splitlines()[0].endswith("arlp.yaml:")
    places = {line.partition(":")[0] for line in problems(error)}
    assert places == {"name", "color", "arlp.port", "timers", "neighbors.GW9.[key]", "lab"}


@pytest.mark.parametrize("content", ["", "- gw1", "name", "a: [", "\t", "name: \x00"])
def test_a_file_that_is_no_configuration_at_all(tmp_path, content):
    file = tmp_path / "arlp.yaml"
    file.write_text(content)
    with pytest.raises(ValueError, match=r"arlp\.yaml:"):
        load(file, GatewayConfig)


def test_a_file_in_another_encoding(tmp_path):
    file = tmp_path / "arlp.yaml"
    file.write_bytes(b"name: \xff\xfe")
    with pytest.raises(ValueError, match=r"arlp\.yaml:"):
        load(file, GatewayConfig)


def test_a_file_that_cannot_be_read_is_another_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "nothing.yaml", GatewayConfig)


def test_the_tls_files_become_contexts(tmp_path, read, folder):
    for name in ("cert.pem", "key.pem", "ca.pem"):
        (folder / name).unlink()
    issue_leaf(create_ca(tmp_path / "ca"), "gw1.corp.example", tmp_path / "leaf")
    for name in ("cert.pem", "key.pem", "ca.pem"):
        (tmp_path / "leaf" / name).rename(folder / name)
    tls = read().tls
    assert tls.client("arlp/1").check_hostname
    assert tls.server("arlp/1").verify_mode is ssl.CERT_REQUIRED
    assert tls.server("http/1.1", client_required=False).verify_mode is ssl.CERT_OPTIONAL


def test_tls_files_with_other_content_are_named(read, folder):
    with pytest.raises(ValueError, match=r"cert\.pem"):
        read().tls.server("arlp/1")
