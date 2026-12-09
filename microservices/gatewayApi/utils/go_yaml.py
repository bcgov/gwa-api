"""Write YAML that Go tools such as deck read back the same way.

PyYAML follows YAML 1.1. Go's YAML parsers, which deck uses, also recognize
some YAML 1.2 forms. PyYAML writes these strings without quotes, so deck reads
them as other types:

- exponent numbers with no decimal point or an unsigned exponent, such as
  ``12345E67``, ``1e5`` or ``1.5e10``, become floats
- ``0o`` octal numbers, such as ``0o17``, become integers
- ``y``, ``Y``, ``n`` and ``N`` become booleans

Portal environment ids are 8 random hex characters, so some look like
``12345E67``. Kong then rejects a plugin config such as an ACL ``allow`` list
with "expected a string" (APS-5207).

GoCompatibleDumper quotes these strings. Its output is otherwise the same as
yaml.dump. Use dump_for_go for any YAML that deck or another Go tool reads.
"""

import re

import yaml

# YAML 1.2 floats that PyYAML does not resolve as floats, so would write plain.
# re.ASCII keeps \d to 0-9, as in Go's float syntax.
_GO_FLOAT = re.compile(r'''^[-+]?(?:\.\d+|\d+(?:\.\d*)?)[eE][-+]?\d+$''', re.ASCII)
_GO_OCTAL_INT = re.compile(r'''^[-+]?0o[0-7]+$''')
_GO_SHORT_BOOL = re.compile(r'''^[yYnN]$''')


class GoCompatibleDumper(yaml.Dumper):
    """yaml.Dumper that also quotes strings a Go YAML parser reads as numbers or booleans."""


# A string that resolves to a non-str tag cannot be written plain, so it is quoted
GoCompatibleDumper.add_implicit_resolver('tag:yaml.org,2002:float', _GO_FLOAT, list('-+0123456789.'))
GoCompatibleDumper.add_implicit_resolver('tag:yaml.org,2002:int', _GO_OCTAL_INT, list('-+0'))
GoCompatibleDumper.add_implicit_resolver('tag:yaml.org,2002:bool', _GO_SHORT_BOOL, list('yYnN'))


def dump_for_go(data, stream=None, **kwargs):
    """yaml.dump, quoting strings that Go YAML parsers would read as another type."""
    return yaml.dump(data, stream, Dumper=GoCompatibleDumper, **kwargs)
