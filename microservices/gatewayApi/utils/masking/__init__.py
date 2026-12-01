"""Mask secrets in Kong gateway configuration and deck output.

What counts as a secret is data in rules.json, shared with the Portal Kong
feeder. The source of truth for rules.json and cases.json is
bcgov/api-services-portal feeds/kong/masking/. Change the rules there first,
then copy both files here.

mask_plugin walks a plugin config. mask_document walks a whole gateway
document. mask() masks deck's human diff: JSON lines are decoded and walked
with the same field rules, and other text is scrubbed. The platform
rate-limiting Redis password and host are then replaced.
"""

import json
import re
from copy import deepcopy
from pathlib import Path

import config

conf = config.Config().data

with Path(__file__).with_name("rules.json").open(encoding="utf-8") as rules_file:
    rules = json.load(rules_file)

MASK = rules["mask"]

vault_reference = re.compile(rules["vaultReference"], re.ASCII)
secret_field_patterns = [
    re.compile(pattern, re.ASCII) for pattern in rules["secretFields"]["patterns"]
]


def _compile_text_rule(rule):
    flags = re.ASCII
    if rule.get("ignoreCase"):
        flags |= re.IGNORECASE
    compiled = dict(rule)
    compiled["regex"] = re.compile(rule["pattern"], flags)
    return compiled


text_rules = [_compile_text_rule(rule) for rule in rules["textRules"]]

_KEY_LINE = re.compile(
    r'^(?P<indent>[ \t]*)"(?P<key>(?:\\.|[^"\\])*)"(?P<sep>\s*:\s*)(?P<value>.+)$'
)
_STRING_LINE = re.compile(
    r'^(?P<indent>[ \t]*)(?P<value>"(?:\\.|[^"\\])*")$'
)
_CLOSE_LINE = re.compile(r"^(?P<indent>[ \t]*)[}\]]$")
_OPEN_LINE = re.compile(r"^(?P<indent>[ \t]*)[{\[]$")


def is_secret_field(key, parent_key):
    name = key.lower()
    by_parent = rules["secretFields"]["byParent"].get(parent_key) or []
    return (
        name in by_parent
        or name in rules["secretFields"]["names"]
        or any(pattern.search(name) for pattern in secret_field_patterns)
    )


def is_secret_name(name):
    compact = re.sub(r"[-_.\s]", "", name.lower(), flags=re.ASCII)
    secret_names = rules["secretNames"]
    return (
        compact in secret_names["names"]
        or any(part in compact for part in secret_names["contains"])
        or any(compact.startswith(prefix) for prefix in secret_names["prefixes"])
        or any(compact.endswith(suffix) for suffix in secret_names["suffixes"])
    )


def is_vault_reference(value):
    return isinstance(value, str) and vault_reference.search(value.strip()) is not None


def mask_if_secret(name, value):
    if is_secret_name(name) and value != "" and not is_vault_reference(value):
        return MASK
    return value


def apply_text_rule(text, rule):
    def replace(match):
        if rule["mask"] == "match":
            return MASK
        parts = ["" if part is None else part for part in match.groups()]
        group_index = rule["group"] - 1
        if rule["mask"] == "group":
            parts[group_index] = MASK
        else:
            parts[group_index] = mask_if_secret(
                parts[rule["nameGroup"] - 1], parts[group_index]
            )
        return "".join(parts)

    return rule["regex"].sub(replace, text)


def scrub_text(text):
    for rule in text_rules:
        text = apply_text_rule(text, rule)
    return text


def mask_name_value_entry(entry):
    separator = entry.find(":")
    if separator <= 0:
        return entry
    name = entry[:separator]
    value = entry[separator + 1 :]
    if mask_if_secret(name.strip(), value.strip()) == MASK:
        return "%s:%s" % (name, MASK)
    return entry


def is_maskable(value):
    if value is None or isinstance(value, (bool, int, float)):
        return False
    return not is_vault_reference(value)


def _visible_consumer_username(key, parent_key):
    # A Kong consumer's username is its name. basic-auth usernames sit under
    # the credential list, so they stay masked.
    return parent_key == "consumers" and key.lower() == "username"


def is_plain_object(value):
    return isinstance(value, dict)


def mask_config(node, path=None):
    """Walk a config tree. path is the keys from the root down to node."""
    if path is None:
        path = ["config"]
    parent_key = path[-1]
    if isinstance(node, list):
        is_name_value_list = parent_key in rules["nameValueLists"]["fields"] and not any(
            key in path for key in rules["nameValueLists"]["except"]
        )
        for index, element in enumerate(node):
            if isinstance(element, str):
                entry = mask_name_value_entry(element) if is_name_value_list else element
                node[index] = scrub_text(entry)
            else:
                mask_config(element, path)
    elif is_plain_object(node):
        for key in list(node.keys()):
            value = node[key]
            if (
                is_secret_field(key, parent_key)
                and is_maskable(value)
                and not _visible_consumer_username(key, parent_key)
            ):
                node[key] = MASK
            elif key in rules["headerMaps"] and is_plain_object(value):
                for name in list(value.keys()):
                    if is_secret_name(name) and is_maskable(value[name]):
                        value[name] = MASK
                mask_config(value, path + [key])
            elif isinstance(value, str):
                node[key] = scrub_text(value)
            else:
                mask_config(value, path + [key])
    return node


def mask_plugin(plugin):
    """Mask plugin.config in place and return the plugin."""
    if is_plain_object(plugin) and is_plain_object(plugin.get("config")):
        mask_config(plugin["config"])
    return plugin


def mask_document(document):
    """Mask a gateway document in place, starting at the document root."""
    return mask_config(document, ["document"])


def _name_value_list(path):
    parent = path[-1] if path else ""
    return parent in rules["nameValueLists"]["fields"] and not any(
        key in path for key in rules["nameValueLists"]["except"]
    )


def _mask_structured(key, parsed, path):
    parent = path[-1] if path else ""
    if _visible_consumer_username(key, parent):
        return scrub_text(parsed) if isinstance(parsed, str) else parsed
    if is_secret_field(key, parent) and is_maskable(parsed):
        return MASK
    if parent in rules["headerMaps"] and is_secret_name(key) and is_maskable(parsed):
        return MASK
    if isinstance(parsed, str):
        return scrub_text(parsed)
    if isinstance(parsed, (dict, list)):
        clone = deepcopy(parsed)
        mask_config(clone, path + [key])
        return clone
    return parsed


def _secret_header_list(path):
    # Route headers are {"X-Api-Key": ["value"]}. Deck prints each value on
    # its own line, so the array key is the header name.
    return (
        len(path) >= 2
        and path[-2] in rules["headerMaps"]
        and is_secret_name(path[-1])
    )


def _mask_array_element(parsed, path):
    if isinstance(parsed, str):
        if _secret_header_list(path) and is_maskable(parsed):
            return MASK
        entry = mask_name_value_entry(parsed) if _name_value_list(path) else parsed
        return scrub_text(entry)
    if isinstance(parsed, (dict, list)):
        clone = deepcopy(parsed)
        mask_config(clone, path)
        return clone
    return parsed


def _unwind(stack, indent):
    while stack and stack[-1]["indent"] >= indent:
        stack.pop()


def _split_comma(body):
    stripped = body.rstrip()
    if stripped.endswith(","):
        return stripped[:-1].rstrip(), ","
    return stripped, ""


def _split_marker(line):
    # An empty string is a substring of every string, so line[:1] must be a
    # real character. Deck prints a blank line after every update block.
    if line and line[0] in "+- " and line[1:].lstrip()[:1] in '"{[]}':
        return line[0], line[1:]
    return "", line


def _rewrite_json_line(body, stack):
    if stack and stack[-1].get("kind") == "skip":
        core, comma = _split_comma(body)
        close_line = _CLOSE_LINE.match(core)
        if close_line and len(close_line.group("indent")) <= stack[-1]["indent"]:
            stack.pop()
            return ("skip-close", comma)
        return ("skip-drop",)

    core, comma = _split_comma(body)
    key_line = _KEY_LINE.match(core)
    if key_line:
        indent = key_line.group("indent")
        try:
            key = json.loads('"%s"' % key_line.group("key"))
        except json.JSONDecodeError:
            return None
        raw_value = key_line.group("value")
        if raw_value in ("{", "["):
            _unwind(stack, len(indent))
            path = [item["key"] for item in stack]
            parent = path[-1] if path else ""
            if is_secret_field(key, parent) and not _visible_consumer_username(key, parent):
                stack.append({"indent": len(indent), "key": key, "kind": "skip"})
                return ("skip-open", "%s\"%s\"%s%s" % (
                    indent,
                    key_line.group("key"),
                    key_line.group("sep"),
                    json.dumps(MASK, ensure_ascii=False),
                ))
            stack.append({
                "indent": len(indent),
                "key": key,
                "kind": "array" if raw_value == "[" else "object",
            })
            return body
        try:
            parsed = json.loads(raw_value)
        except json.JSONDecodeError:
            return None
        _unwind(stack, len(indent))
        masked = _mask_structured(key, parsed, [item["key"] for item in stack])
        if masked == parsed:
            return body
        return "%s\"%s\"%s%s%s" % (
            indent,
            key_line.group("key"),
            key_line.group("sep"),
            json.dumps(masked, ensure_ascii=False),
            comma,
        )

    close_line = _CLOSE_LINE.match(core)
    if close_line:
        _unwind(stack, len(close_line.group("indent")))
        return body

    open_line = _OPEN_LINE.match(core)
    if open_line:
        _unwind(stack, len(open_line.group("indent")))
        return body

    string_line = _STRING_LINE.match(core)
    if string_line:
        try:
            parsed = json.loads(string_line.group("value"))
        except json.JSONDecodeError:
            return None
        indent = string_line.group("indent")
        _unwind(stack, len(indent))
        masked = _mask_array_element(parsed, [item["key"] for item in stack])
        if masked == parsed:
            return body
        return "%s%s%s" % (indent, json.dumps(masked, ensure_ascii=False), comma)
    return None


def _mask_deck_text(payload):
    ends_newline = payload.endswith("\n")
    stack = []
    lines = []
    for line in payload.splitlines():
        marker, body = _split_marker(line)
        rewritten = _rewrite_json_line(body, stack)
        if isinstance(rewritten, tuple):
            if rewritten[0] == "skip-open":
                lines.append(marker + rewritten[1])
            elif rewritten[0] == "skip-close" and rewritten[1] and lines:
                lines[-1] = lines[-1] + rewritten[1]
            continue
        if rewritten is None:
            rewritten = scrub_text(body)
        lines.append(marker + rewritten)
    text = "\n".join(lines)
    if ends_newline:
        text += "\n"
    return text


def _scrub_private_keys(text):
    # Only this rule may see the joined diff. The other text rules treat a
    # JSON line as an assignment and would mask values the field rules keep.
    for rule in text_rules:
        if rule["name"] == "private-key-block":
            return apply_text_rule(text, rule)
    return text


def mask(payload):
    """Mask deck stdout, then the platform Redis password and host.

    Deck prints certificate keys across real newlines, so the line walk cannot
    see a whole PEM. The private-key rule matches across those newlines.
    """
    returned = _scrub_private_keys(_mask_deck_text(payload))
    redis = conf["plugins"]["rate_limiting"]
    for val in (redis["redis_password"], redis["redis_host"]):
        if isinstance(val, str) and val != "":
            returned = returned.replace(val, MASK)
    return returned
