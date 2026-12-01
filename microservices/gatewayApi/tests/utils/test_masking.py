import json
import re
from copy import deepcopy
from pathlib import Path

import pytest

from utils.masking import mask, mask_plugin, scrub_text

CASES_PATH = Path(__file__).resolve().parents[2] / "utils" / "masking" / "cases.json"
RULES_PATH = CASES_PATH.with_name("rules.json")
with CASES_PATH.open(encoding="utf-8") as cases_file:
    SHARED_CASES = json.load(cases_file)["cases"]
with RULES_PATH.open(encoding="utf-8") as rules_file:
    RULES = json.load(rules_file)

CERT_DIFF = """\
updating certificate 8fc131ef-9752-43a4-ba70-eb10ba442d4e
-  "key": "-----BEGIN PRIVATE KEY-----\\nOLDPRIVATEKEYDATA\\n-----END PRIVATE KEY-----",
+  "key": "-----BEGIN PRIVATE KEY-----\\nNEWPRIVATEKEYDATA\\n-----END PRIVATE KEY-----",
-  "key_alt": "-----BEGIN RSA PRIVATE KEY-----\\nOLDALTKEYDATA\\n-----END RSA PRIVATE KEY-----",
+  "key_alt": "-----BEGIN OPENSSH PRIVATE KEY-----\\nNEWALTKEYDATA\\n-----END OPENSSH PRIVATE KEY-----",
   "cert": "-----BEGIN CERTIFICATE-----\\nMIIBCERTBODY\\n-----END CERTIFICATE-----"
"""


def _case_id(case):
    return "%s: %s" % (case["kind"], case["name"])


@pytest.mark.parametrize("case", SHARED_CASES, ids=_case_id)
def test_shared_masking_case(case):
    if case["kind"] == "plugin":
        actual = mask_plugin(deepcopy(case["input"]))
    elif case["kind"] == "text":
        actual = scrub_text(case["input"])
    else:
        raise AssertionError("unknown case kind %s" % case["kind"])
    assert actual == case["expected"]


def test_mask_certificate_update_diff():
    masked = mask(CERT_DIFF)
    assert "BEGIN PRIVATE KEY" not in masked
    assert "BEGIN RSA PRIVATE KEY" not in masked
    assert "BEGIN OPENSSH PRIVATE KEY" not in masked
    assert "OLDPRIVATEKEYDATA" not in masked
    assert "NEWPRIVATEKEYDATA" not in masked
    assert "OLDALTKEYDATA" not in masked
    assert "NEWALTKEYDATA" not in masked
    assert "-----BEGIN CERTIFICATE-----\\nMIIBCERTBODY\\n-----END CERTIFICATE-----" in masked


def test_mask_nested_plugin_secret():
    diff = """\
-      "client_secret": "s9",
+      "password": "nested-secret",
       "client_id": "my-client"
"""
    masked = mask(diff)
    assert "s9" not in masked
    assert "nested-secret" not in masked
    assert '"client_secret": "****"' in masked
    assert '"password": "****"' in masked
    assert '"client_id": "my-client"' in masked


def test_mask_auth_header_line():
    diff = """\
+        "Authorization:Bearer abc123def",
         "X-Request-Source:portal"
"""
    masked = mask(diff)
    assert "abc123def" not in masked
    assert "Authorization:Bearer ****" in masked
    assert "X-Request-Source:portal" in masked


def test_mask_replaces_platform_redis_literals():
    from utils.masking import conf

    redis = conf["plugins"]["rate_limiting"]
    host = redis["redis_host"]
    password = redis["redis_password"]
    masked = mask("redis %s %s end" % (host, password))
    assert host not in masked
    assert password not in masked
    assert masked == "redis **** **** end"


# Shape captured from `deck gateway diff` 1.53.1: blank lines between blocks,
# certificate keys wrapped across real newlines, and route header values on
# their own lines. The key body is fake.
REAL_DECK_DIFF = """\
updating certificate 8fc131ef-9752-43a4-ba70-eb10ba442d4e  {
   "cert": "-----BEGIN CERTIFICATE-----
MIIBCERTBODY
-----END CERTIFICATE-----
",
-  "key": "-----BEGIN PRIVATE KEY-----
OLDPRIVATEKEYDATA
-----END PRIVATE KEY-----
",
+  "key": "-----BEGIN PRIVATE KEY-----
NEWPRIVATEKEYDATA
-----END PRIVATE KEY-----
",
 }

updating route maskfix-route  {
   "headers": {
     "X-Api-Key": [
-      "old-header-secret"
+      "new-header-secret"
     ]
   }
 }

updating plugin rate-limiting for route maskfix-route  {
   "config": {
     "redis": {
       "host": "redis.platform.internal",
-      "password": "old-redis-secret",
+      "password": "new-redis-secret",
       "username": "platform-user"
     }
   }
 }
"""


def test_mask_real_deck_diff():
    masked = mask(REAL_DECK_DIFF)
    assert "BEGIN PRIVATE KEY" not in masked
    assert "OLDPRIVATEKEYDATA" not in masked
    assert "NEWPRIVATEKEYDATA" not in masked
    assert "BEGIN CERTIFICATE" in masked
    assert "MIIBCERTBODY" in masked
    assert "old-header-secret" not in masked
    assert "new-header-secret" not in masked
    assert "old-redis-secret" not in masked
    assert "new-redis-secret" not in masked
    assert "redis.platform.internal" not in masked
    assert "platform-user" not in masked


def test_mask_allows_blank_lines():
    assert mask("a\n\nb") == "a\n\nb"


def test_mask_skips_empty_redis_literals(monkeypatch):
    from utils import masking

    rate = masking.conf["plugins"]["rate_limiting"]
    monkeypatch.setitem(rate, "redis_password", "")
    monkeypatch.setitem(rate, "redis_host", "")
    assert masking.mask("a b") == "a b"


def _all_strings(value):
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [item for child in value.values() for item in _all_strings(child)]
    if isinstance(value, list):
        return [item for child in value for item in _all_strings(child)]
    return []


CASE_STRINGS = [text for case in SHARED_CASES for text in _all_strings(case["input"])]
PLUGIN_CASES = [case for case in SHARED_CASES if case["kind"] == "plugin"]


def _deck_diff(document):
    rendered = json.dumps(document, indent=2, ensure_ascii=False)
    return "\n".join("+" + line for line in rendered.splitlines())


def _parse_deck_diff(masked):
    return json.loads("\n".join(line[1:] for line in masked.splitlines()))


@pytest.mark.parametrize("case", PLUGIN_CASES, ids=lambda case: case["name"])
def test_mask_plugin_case_as_deck_diff(case):
    original = deepcopy(case["input"])
    expected = mask_plugin(deepcopy(case["input"]))
    parsed = _parse_deck_diff(mask(_deck_diff(original)))
    assert parsed == expected


def test_mask_keeps_consumer_username():
    document = {
        "consumers": [
            {
                "username": "client-123",
                "custom_id": "client-123",
                "plugins": [
                    {
                        "name": "rate-limiting",
                        "config": {
                            "redis": {"username": "redis-user", "password": "pw"}
                        },
                    }
                ],
            }
        ]
    }
    parsed = _parse_deck_diff(mask(_deck_diff(document)))
    consumer = parsed["consumers"][0]
    assert consumer["username"] == "client-123"
    assert consumer["custom_id"] == "client-123"
    assert consumer["plugins"][0]["config"]["redis"]["username"] == "****"
    assert consumer["plugins"][0]["config"]["redis"]["password"] == "****"


@pytest.mark.parametrize("rule", RULES["textRules"], ids=lambda rule: rule["name"])
def test_text_rule_is_valid_and_covered(rule):
    flags = re.ASCII
    if rule.get("ignoreCase"):
        flags |= re.IGNORECASE
    regex = re.compile(rule["pattern"], flags)
    matches = [match for text in CASE_STRINGS for match in regex.finditer(text)]
    assert matches, "no case exercises this rule"
    if rule["mask"] == "match":
        return
    for match in matches:
        assert "".join(part or "" for part in match.groups()) == match.group(0)
        assert rule["group"] <= len(match.groups())
        if rule["mask"] == "group-if-secret-name":
            assert rule["nameGroup"] <= len(match.groups())
