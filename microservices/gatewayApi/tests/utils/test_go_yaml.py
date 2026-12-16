import pytest
import yaml

from utils.go_yaml import dump_for_go

# Strings PyYAML writes plain but deck (Go) reads as another type (APS-5207).
# Checked against deck 1.53.1: each of these came back as a float, int or bool.
GO_MISREAD_STRINGS = [
    "12345E67",  # Portal environment appId shape that broke an ACL allow list
    "49016E74",
    "5739E116",
    "123456E7",
    "1234E567",  # too large for a float, but quoting it does no harm
    "1e5",
    "1E5",
    "1.5e10",
    "-1e3",
    "+1e3",
    ".5e3",
    "0o17",
    "y",
    "Y",
    "n",
    "N",
]

# Strings that are not affected: they must still be written exactly as yaml.dump does
UNCHANGED_STRINGS = ["ABCDEF12", "E123", "123E", "12E", "ns.gw-repro", "httpbin.org", "yes", "12345678", "0x1F", "no"]


@pytest.mark.parametrize("value", GO_MISREAD_STRINGS)
def test_quotes_strings_go_reads_as_another_type(value):
    out = dump_for_go({"allow": [value]})

    assert out in ("allow:\n- '%s'\n" % value, 'allow:\n- "%s"\n' % value)
    assert yaml.safe_load(out) == {"allow": [value]}


def test_plain_yaml_dump_leaves_these_unquoted():
    # The behaviour this module exists to work around
    assert yaml.dump({"allow": ["12345E67"]}) == "allow:\n- 12345E67\n"
    assert yaml.dump({"v": "y"}) == "v: y\n"


@pytest.mark.parametrize("value", UNCHANGED_STRINGS)
def test_other_strings_match_yaml_dump(value):
    data = {"allow": [value]}
    assert dump_for_go(data) == yaml.dump(data)


def test_non_string_values_stay_unquoted():
    data = {"connect_timeout": 60000, "enabled": True, "ratio": 1.5, "big": 1.2345e71, "none": None}
    assert dump_for_go(data) == yaml.dump(data)
    assert yaml.safe_load(dump_for_go(data)) == data


def test_acl_plugin_config_round_trips_as_strings():
    payload = '''
_format_version: '3.0'
services:
- name: svc
  host: httpbin.org
  tags:
  - ns.gw-repro
  plugins:
  - name: acl
    tags:
    - ns.gw-repro
    config:
      hide_groups_header: true
      allow: [ "12345E67", "ABCDEF12" ]
'''
    gw_config = yaml.load(payload, Loader=yaml.FullLoader)

    out = dump_for_go(gw_config)

    assert "- '12345E67'" in out
    assert "- ABCDEF12" in out
    assert yaml.safe_load(out) == gw_config


def test_writes_to_stream(tmp_path):
    path = tmp_path / "config-00.yaml"
    with open(path, "w") as file:
        dump_for_go({"allow": ["12345E67"]}, file)

    assert path.read_text() == "allow:\n- '12345E67'\n"
