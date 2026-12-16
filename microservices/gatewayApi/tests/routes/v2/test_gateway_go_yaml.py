"""Publishing writes config for deck with Go-safe quoting (APS-5207).

The Portal generates environment ids such as 12345E67. PyYAML's yaml.dump
writes that string without quotes, deck (Go) reads it as the float 1.2345e+71,
and Kong rejects an ACL allow list with "expected a string".
"""
import glob
import json
import os

import yaml

CONFIG_WITH_EXPONENT_LIKE_ID = '''
services:
- name: my-service
  host: myupstream.local
  tags: ["ns.mytest"]
  plugins:
  - name: acl
    tags: ["ns.mytest"]
    config:
      hide_groups_header: true
      allow: [ "12345E67", "ABCDEF12" ]
  routes:
  - name: route-1
    hosts: [ myapi.api.gov.bc.ca ]
    tags: ["ns.mytest"]
'''


def capture_deck_input(mocker, app, path):
    """Replace deck with a fake that records the config files of the validate call.

    Patches Popen in the module the registered view runs from: the app fixture
    re-imports route modules, so the module in sys.modules may be a newer copy.
    """
    seen = {}

    class FakeDeck:
        def __init__(self, args, **kwargs):
            if "validate" in args:
                state_folder = args[-1]
                seen["files"] = {
                    os.path.basename(path): open(path).read()
                    for path in sorted(glob.glob(os.path.join(state_folder, "config-*.yaml")))
                }
            self.returncode = 0

        def communicate(self):
            return b"Deck reported no changes", None

    endpoint, _ = app.url_map.bind("localhost").match(path, method="PUT")
    view = app.view_functions[endpoint]
    while hasattr(view, "__wrapped__"):
        view = view.__wrapped__
    mocker.patch.dict(view.__globals__, {"Popen": FakeDeck})
    return seen


def assert_ids_reach_deck_as_strings(seen):
    assert list(seen["files"].keys()) == ["config-00.yaml"]
    written = seen["files"]["config-00.yaml"]
    assert "- '12345E67'" in written
    assert "- ABCDEF12" in written
    plugin = yaml.safe_load(written)["services"][0]["plugins"][0]
    assert plugin["config"]["allow"] == ["12345E67", "ABCDEF12"]


def test_v2_publish_quotes_exponent_like_ids_for_deck(app, client, mocker):
    seen = capture_deck_input(mocker, app, "/v2/namespaces/mytest/gateway")

    response = client.put('/v2/namespaces/mytest/gateway',
                          json={"configFile": CONFIG_WITH_EXPONENT_LIKE_ID, "dryRun": True})

    assert response.status_code == 200, json.dumps(response.json)
    assert_ids_reach_deck_as_strings(seen)


def test_v1_publish_quotes_exponent_like_ids_for_deck(app, client, mocker):
    seen = capture_deck_input(mocker, app, "/v1/namespaces/mytest/gateway")

    response = client.put('/v1/namespaces/mytest/gateway',
                          json={"configFile": CONFIG_WITH_EXPONENT_LIKE_ID, "dryRun": True})

    assert response.status_code == 200, json.dumps(response.json)
    assert_ids_reach_deck_as_strings(seen)
