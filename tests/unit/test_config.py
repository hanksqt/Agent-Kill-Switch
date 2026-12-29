"""The configuration files (Section 4.11): every key, and every way to get one wrong.

The shape and a few cases are from Agent-Border-Router tests/unit/test_config.py, commit 1e014c5.
The models are others.
"""

import copy
import ssl
from ipaddress import IPv4Address
from itertools import combinations
from pathlib import Path

import pytest
import yaml

from arlp.config import GatewayConfig, IssuerConfig, load
from arlp.crypto.keys import private_from_seed, public_hex
from arlp.crypto.pki import create_ca, issue_leaf

SOC1, SOC2, GW1, NEW = (
    public_hex(private_from_seed(bytes([n]) * 32)) for n in (0x01, 0x02, 0x11, 0x12)
)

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
                node = node[part] if isinstance(node, list) else node.setdefault(part, {})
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
                "margin_ms": 1,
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
        "margin_ms": 1,
        "start_limit_ms": 300,
        "report_ms": 400,
    }
    assert config.names == {"tools-hq.corp.example": IPv4Address("10.1.21.2")}
    assert config.routes["mcp/hq"].url == "https://tools-hq.corp.example:9443/mcp"
    assert (config.routes["mcp/hq"].kind, config.routes["a2a/worker"].kind) == ("mcp", "a2a")
    assert (config.admin_socket, config.log) == (Path("admin.sock"), Path("events.jsonl"))
    assert config.lab == {"mode": "poll"}


@pytest.mark.parametrize(
    "url",
    [
        # RFC 3986, Section 3.3. A percent sign stands before two hex digits
        "https://tools-hq.corp.example/a/B9-._~!$&'()*+,;=:@/%2F%c3/",
        "https://tools-hq.corp.example",
        "https://tools-hq.corp.example:1/mcp",
        "https://tools-hq.corp.example:65535/mcp",
    ],
)
def test_a_url_may_have_any_port_and_every_letter_of_a_path(read, url):
    config = read({"routes": {"mcp": {"url": url, "kind": "mcp"}}})
    assert config.routes["mcp"].url == url


def test_nobody_changes_a_configuration_after_it_was_checked(read):
    config = read()
    for section, name in ((config, "name"), (config.timers, "lease_ms"), (config.arlp, "port")):
        with pytest.raises(ValueError, match="frozen"):
            setattr(section, name, getattr(section, name))


def test_every_other_key_of_an_issuer(read):
    realm = "http://127.0.0.1:8180/realms/corp"  # as in Section 7.5
    keycloak = {
        "issuer": realm,
        "audience": "https://soc1.corp.example",
        "metadata": f"{realm}/.well-known/ssf-configuration",
        "subjects": {"5f0c0f5e-0000-4000-8000-000000000001": "triage"},
    }
    config = read(
        {"state": "state", "signals": [SOAR, keycloak], "readers": ["soar.corp.example"]}, ISSUER
    )
    assert (config.state, config.readers) == (Path("state"), ("soar.corp.example",))
    keys = {name: key.public_bytes_raw().hex() for name, key in config.issuers.items()}
    assert keys == {"soc1.corp.example": SOC1, "soc2.corp.example": SOC2}
    soar, keycloak = config.signals
    assert (soar.issuer, soar.audience) == ("https://soar.corp.example", "soc1")
    assert (soar.subjects, soar.metadata) == ("agents", None)
    assert soar.key.public_bytes_raw().hex() == GW1
    assert keycloak.key is None
    assert keycloak.metadata == f"{realm}/.well-known/ssf-configuration"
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
        (("issuers", "soc3_corp"), NEW),
        (("issuers", "soc3.corp.example"), "8a88"),
        (("neighbors", "GW2"), "10.1.2.2"),
        (("neighbors", "gw3.corp.example"), "10.1.3"),
        (("names", "*.corp.example"), "10.1.3.2"),
        (("tokens", "issuer"), "with space"),
        (("tokens", "issuer"), ""),
        (("tokens", "issuer"), "x" * 256),
        (("tokens", "key"), SOC1.upper()),
        (("timers", "lease_ms"), 0),
        (("timers", "margin_ms"), -1),
        (("timers", "report_ms"), 2**32),  # a lease has 4 octets for its length (3.9)
        (("timers", "report_ms"), "5s"),
        (("timers", "report_ms"), "5000"),
        (("timers", "start_limit_ms"), True),
        (("routes", "/mcp/hq"), {"url": "https://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp//hq"), {"url": "https://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp/../hq"), {"url": "https://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp", "kind": "http"}),
        (("routes", "mcp"), {"url": "http://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "http://127.0.0.1/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://10.1.21.2/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://A.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "HTTPS://a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://me:secret@a.example/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp?x=1", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp#x", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example:0/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example:65536/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example:/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example\n/mcp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/m cp", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/mcp ", "kind": "mcp"}),
        (("routes", "mcp"), {"url": "https://a.example/\u00fc", "kind": "mcp"}),
        # Whoever sends one of these has to escape it first, and then the path is another one
        *(
            (("routes", "mcp"), {"url": f"https://a.example/{path}", "kind": "mcp"})
            for path in [*'"<>[]\\^`{|}', "%", "%4", "%4g"]
        ),
        (("routes", "mcp"), {"url": "https://a.example?", "kind": "mcp"}),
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
        {"audience": None},  # it would have to take events that are meant for somebody else
        {"key": None, "metadata": "soar"},
        {"key": None, "metadata": "http://soar.corp.example/x"},
        {"key": None, "metadata": "http://10.1.12.2/x"},
        {"key": None, "metadata": "http://localhost/x"},
        {"key": None, "metadata": "http://127.0.0.1:0/x"},
        {"key": None, "metadata": "http://127.0.0.1@soar.corp.example/x"},
        {"key": None, "metadata": "http://127.0.0.1:80@soar.corp.example/x"},
        {"key": None, "metadata": "http://127.0.0.1.corp.example/x"},
        {"key": None, "metadata": "ftp://127.0.0.1/x"},
    ],
)
def test_a_transmitter_needs_one_way_to_its_keys_and_known_subjects(read, change):
    broken = {key: value for key, value in (SOAR | change).items() if value is not None}
    with pytest.raises(ValueError, match=r"signals\.0"):
        read({"signals": [broken]}, ISSUER)


def test_a_transmitter_is_there_only_once(read):
    """An event only says who has sent it, so nobody could tell which audience and key count."""
    other = SOAR | {"issuer": "https://other.corp.example"}
    assert len(read({"signals": [SOAR, other]}, ISSUER).signals) == 2
    with pytest.raises(ValueError) as error:
        read({"signals": [SOAR, other, SOAR | {"audience": "x", "kee": 1}]}, ISSUER)
    assert problems(error) == [
        f"signals: {SOAR['issuer']} is there twice",
        "signals.2.kee: Extra inputs are not permitted",
    ]
    nobody = {key: value for key, value in SOAR.items() if key != "issuer"}
    with pytest.raises(ValueError) as error:
        read({"signals": [nobody, nobody]}, ISSUER)
    assert problems(error) == [f"signals.{n}.issuer: Field required" for n in (0, 1)]


@pytest.mark.parametrize("text", [GATEWAY, ISSUER])
def test_two_issuers_never_have_the_same_key(read, text):
    """Whoever has it could lift the stops of both. It happens when somebody copies a key file."""
    issuers = {"soc1.corp.example": SOC1, "soc2.corp.example": SOC1, "SOC3": NEW}
    with pytest.raises(ValueError) as error:
        read({"issuers": issuers}, text)
    assert (
        problems(error)[0] == "issuers: soc1.corp.example and soc2.corp.example have the same key"
    )
    assert any(problem.startswith("issuers.SOC3") for problem in problems(error))
    with pytest.raises(ValueError) as error:
        read({"issuers": {"soc1.corp.example": None, "soc2.corp.example": None}}, text)
    assert "same key" not in str(error.value)


def test_a_key_that_yaml_takes_for_a_number_is_compared_too(read):
    """Without quotes, 64 digits are no text."""
    issuers = {name: int("1" * 64) for name in ("soc1.corp.example", "soc2.corp.example")}
    with pytest.raises(ValueError, match="have the same key"):
        read({"issuers": issuers})


@pytest.mark.parametrize("path", ["", "a\0b"])
@pytest.mark.parametrize("key", ["admin_socket", "log", "state"])
def test_a_path_that_no_file_can_have_is_a_problem(read, key, path):
    with pytest.raises(ValueError) as error:
        read({key: path}, ISSUER)
    assert problems(error) == [f"{key}: not a path: {path!r}"]


def test_a_wrong_metadata_url_is_told_both_forms(read):
    keycloak = SOAR | {"metadata": "http://localhost:8180/realms/corp"}
    del keycloak["key"]
    with pytest.raises(ValueError) as error:
        read({"signals": [keycloak]}, ISSUER)
    assert problems(error) == [
        "signals.0.metadata: expected an https URL with a name, or http://127.0.0.1:8180/... on "
        "this machine"
    ]


@pytest.mark.parametrize(
    ("subjects", "place"),
    [
        ("agent", "signals.0.subjects.agents: Input should be 'agents'"),
        (["agents"], "signals.0.subjects.agents: Input should be 'agents'"),
        ({"with space": "triage"}, "signals.0.subjects.map.with space.[key]: String should"),
        ({"u-1": ""}, "signals.0.subjects.map.u-1: String should"),
    ],
)
def test_wrong_subjects_are_one_problem(read, subjects, place):
    with pytest.raises(ValueError) as error:
        read({"signals": [SOAR | {"subjects": subjects}]}, ISSUER)
    [line] = problems(error)
    assert line.startswith(place)


@pytest.mark.parametrize("reader", ["SOAR.corp.example", "", 5])
def test_a_reader_is_the_name_of_a_node(read, reader):
    with pytest.raises(ValueError, match=r"readers\.0"):
        read({"readers": [reader]}, ISSUER)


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
        "timers.margin_ms: lease_ms must be more than interval_ms and margin_ms together, "
        "or gateways open and close all the time"
    ]
    assert read({"timers": {"lease_ms": 2501}}).timers.lease_ms == 2501


@pytest.mark.parametrize(
    ("wrong", "lease", "count"),
    [
        ({"interval_ms": "2s"}, 501, 2),
        ({"interval_ms": "2s"}, 502, 1),  # an interval of 1 ms would do
        ({"margin_ms": 0}, 2001, 2),
        ({"margin_ms": 0}, 2002, 1),
    ],
)
def test_a_wrong_timer_counts_as_the_best_that_it_could_be(read, wrong, lease, count):
    with pytest.raises(ValueError) as error:
        read({"timers": {"lease_ms": lease} | wrong})
    assert len(problems(error)) == count


@pytest.mark.parametrize("value", [None, "", "0", "yes"])
def test_lab_switches_need_the_lab(read, monkeypatch, value):
    if value is not None:
        monkeypatch.setenv("ARLP_LAB", value)
    with pytest.raises(ValueError) as error:
        read({"lab": {"mode": "push"}})
    assert problems(error) == ["lab: lab switches need ARLP_LAB=1 in the environment"]


def test_an_empty_section_for_the_lab_is_no_switch(read):
    assert read(text=GATEWAY + "lab:\n").lab is None


@pytest.mark.parametrize(
    ("changes", "text", "places"),
    [
        (
            {"timers": {"lease_ms": 1000, "report": 5}},
            GATEWAY,
            {"timers.margin_ms", "timers.report"},
        ),
        (
            {"signals": [{"issuer": "a", "audience": "b", "kee": 1, "subjects": "agents"}]},
            ISSUER,
            {"signals.0.metadata", "signals.0.kee"},
        ),
        ({"timers": {"lease_ms": 0}}, GATEWAY, {"timers.lease_ms"}),  # one problem, one line
        ({"signals": [SOAR | {"key": "8a88"}]}, ISSUER, {"signals.0.key"}),
    ],
)
def test_a_check_of_two_keys_hides_no_other_problem(read, changes, text, places):
    with pytest.raises(ValueError) as error:
        read(changes, text)
    assert {line.partition(":")[0] for line in problems(error)} == places


# One wrong thing each. The first ones of both lists are those that need two keys to see
MISTAKES = [
    (GATEWAY, ("neighbors", "gw1.corp.example"), "10.1.1.2"),
    (GATEWAY, ("issuers", "gw1.corp.example"), GW1),
    (GATEWAY, ("timers", "lease_ms"), 2),
    (GATEWAY, "lab", {"mode": "poll"}),
    (GATEWAY, ("tls", "key"), "nowhere"),
    (GATEWAY, ("arlp", "port"), 0),
    (GATEWAY, ("issuers", "soc2.corp.example"), "8139"),
    (GATEWAY, ("issuers", "SOC3"), NEW),
    (GATEWAY, ("neighbors", "gw2.corp.example"), "10.1.2"),
    (GATEWAY, ("neighbors", "GW3"), "10.1.3.2"),
    (GATEWAY, ("timers", "margin_ms"), 2**32),
    (GATEWAY, ("timers", "interval_ms"), "2s"),
    (GATEWAY, ("timers", "report"), 5),
    (GATEWAY, ("tokens", "key"), None),
    (ISSUER, ("issuers", "soc1.corp.example"), None),
    (ISSUER, ("signals", 0, "metadata"), "https://soar.corp.example/x"),  # and there is a key
    (ISSUER, ("neighbors", "soc1.corp.example"), "10.1.11.2"),
    (ISSUER, ("issuers", "soc2.corp.example"), "8139"),
    (ISSUER, ("signals", 0, "key"), "8a88"),
    (ISSUER, ("signals", 0, "subjects"), "everybody"),
    (ISSUER, ("signals", 0, "audience"), None),
    (ISSUER, "readers", ["SOAR"]),
]


def test_two_mistakes_are_two_problems(read):
    def wrong(text, *changes):
        with pytest.raises(ValueError) as error:
            read({"signals": [SOAR]} | dict(changes) if text is ISSUER else dict(changes), text)
        return sorted(problems(error))

    for (text, *one), (other_text, *two) in combinations(MISTAKES, 2):
        if text is other_text:
            [first], [second] = wrong(text, one), wrong(text, two)
            assert wrong(text, one, two) == sorted([first, second])


@pytest.mark.parametrize(
    ("path", "value", "second"),
    [
        (("signals", 0, "metadata"), "soar", "expected an https URL"),
        ("lab", 5, "Input should be a valid dictionary"),
        ("lab", {1: 2}, "Input should be a valid string"),
    ],
)
def test_one_value_can_have_two_problems(read, path, value, second):
    with pytest.raises(ValueError) as error:
        read({"signals": [SOAR], path: value}, ISSUER)
    assert len(problems(error)) == 2
    assert any(second in line for line in problems(error))


@pytest.mark.parametrize("name", [None, "SOC1"])
def test_nobody_compares_with_a_name_that_is_wrong(read, name):
    with pytest.raises(ValueError) as error:
        read({"name": name, ("neighbors", None): "10.1.1.2"}, ISSUER)
    assert {line.partition(":")[0] for line in problems(error)} == {"name", "neighbors.None.[key]"}


def test_a_section_that_is_no_section_is_one_problem(read):
    """The checks that need two keys must not fall over it."""
    for path in ("issuers", "neighbors", "timers", "signals"):
        for value in (5, "gw1.corp.example", ["gw1.corp.example"]):
            with pytest.raises(ValueError) as error:
                read({path: value}, ISSUER)
            [line] = problems(error)
            assert line.startswith(path) and "YAML" not in line


def test_every_shared_key_and_every_name_that_is_there_twice_is_a_problem(read):
    with pytest.raises(ValueError) as error:
        read(
            {
                ("issuers", "a.example"): NEW,
                ("issuers", "b.example"): NEW,
                ("issuers", "c.example"): GW1,
                ("issuers", "d.example"): GW1,
                "signals": [SOAR | {"issuer": name} for name in ("x", "y", "x", "y", "x", "z")],
            },
            ISSUER,
        )
    assert sorted(problems(error)) == [
        "issuers: a.example and b.example have the same key",
        "issuers: c.example and d.example have the same key",
        "signals: x is there twice",
        "signals: y is there twice",
    ]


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
    assert places == {
        "name",
        "color",
        "arlp.port",
        "timers.margin_ms",
        "neighbors.GW9.[key]",
        "lab",
    }


@pytest.mark.parametrize(
    ("again", "says"),
    [
        ("neighbors: {gw3.corp.example: 10.1.3.2}\n", "neighbors"),
        ('names: {db.corp.example: 10.1.3.2, "db.corp.example": 10.1.3.3}\n', "db.corp.example"),
    ],
)
def test_a_key_that_is_there_twice_does_not_replace_the_first_one(folder, again, says):
    (folder / "arlp.yaml").write_text(GATEWAY.replace("DIR", str(folder)) + again)
    with pytest.raises(ValueError) as error:
        load(folder / "arlp.yaml", GatewayConfig)
    assert problems(error) == [f"line 10: the key '{says}' is there twice"]


def test_keys_that_are_there_twice_hide_no_other_problem(folder):
    text = GATEWAY.replace("DIR", str(folder)).replace("arlp: {", "arlp: {port: 5, port: 0, ")
    file = folder / "arlp.yaml"
    file.write_text(f"{text}neighbors: {{}}\ncolor: red\n")
    with pytest.raises(ValueError) as error:
        load(file, GatewayConfig)
    assert problems(error) == [
        "line 4: the key 'port' is there twice",
        "line 10: the key 'neighbors' is there twice",
        "arlp.port: Input should be greater than or equal to 1",
        "color: Extra inputs are not permitted",
    ]
    file.write_text(f"{text}color: [\n")  # from here on nobody can say what the file means
    with pytest.raises(ValueError) as error:
        load(file, GatewayConfig)
    assert problems(error)[:2] == [
        "line 4: the key 'port' is there twice",
        "cannot be read as YAML: while parsing a flow node",
    ]


def test_a_key_that_replaces_a_merged_one_is_not_there_twice(folder):
    text = GATEWAY.replace("DIR", str(folder)).replace("arlp: {", "arlp: &one {port: 5, ")
    text = text.replace("https: {", "https: {<<: *one, port: 6, ")
    (folder / "arlp.yaml").write_text(text)
    config = load(folder / "arlp.yaml", GatewayConfig)
    assert (config.arlp.port, config.https.port) == (5, 6)


@pytest.mark.parametrize(
    "content",
    [
        *("", "- gw1", "name", "a: [", "\t", "name: \x00"),
        *("name: 2026-13-45", "name: !!int abc", "[" * 20_000, "{[a]: b}"),
        *("name: !!int ''", "name: !!bool maybe", "name: !!timestamp soon"),
    ],
)
def test_a_file_that_is_no_configuration_at_all(tmp_path, content):
    file = tmp_path / "arlp.yaml"
    file.write_text(content)
    with pytest.raises(ValueError, match=r"arlp\.yaml:"):
        load(file, GatewayConfig)


def test_a_file_cannot_run_code(tmp_path):
    file = tmp_path / "arlp.yaml"
    file.write_text(f"name: !!python/object/apply:os.mkdir [{tmp_path / 'ran'}]")
    with pytest.raises(ValueError, match="could not determine a constructor"):
        load(file, GatewayConfig)
    assert not (tmp_path / "ran").exists()


def test_a_file_in_another_encoding(tmp_path):
    file = tmp_path / "arlp.yaml"
    file.write_bytes(b"name: \xff\xfe")
    with pytest.raises(ValueError, match=r"arlp\.yaml:"):
        load(file, GatewayConfig)


def test_a_file_that_cannot_be_read_is_another_error(tmp_path):
    with pytest.raises(FileNotFoundError):
        load(tmp_path / "nothing.yaml", GatewayConfig)


@pytest.fixture
def certificate(tmp_path, folder):
    """Real files in the place of the empty ones."""
    issue_leaf(create_ca(tmp_path / "ca"), "gw1.corp.example", tmp_path / "leaf")
    for name in ("cert.pem", "key.pem", "ca.pem"):
        (tmp_path / "leaf" / name).replace(folder / name)


def test_the_tls_files_become_contexts(certificate, read):
    tls = read().tls
    assert tls.client("arlp/1").check_hostname
    assert tls.server("arlp/1").verify_mode is ssl.CERT_REQUIRED
    assert tls.server("http/1.1", client_required=False).verify_mode is ssl.CERT_OPTIONAL


def test_tls_files_with_other_content_are_named(read, folder):
    with pytest.raises(ValueError, match=r"cert\.pem"):
        read().tls.server("arlp/1")


@pytest.mark.parametrize("name", ["cert.pem", "key.pem", "ca.pem"])
def test_tls_files_that_are_gone_are_named(certificate, read, folder, name):
    tls = read().tls
    (folder / name).unlink()
    with pytest.raises(ValueError, match=r"cert\.pem, its key or its CA: .*No such file"):
        tls.client("arlp/1")
