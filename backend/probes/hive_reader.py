"""Reads chosen keys out of a Windows registry file and prints them as JSON.

    python3 hive_reader.py <hive file> <key path> [<key path> ...]

The registry ("hive") files come from a stranger's drive and can be damaged, so locks.py runs this
as a separate program without root rights: if it crashes on a bad file, Pulse keeps running.

Output: {"<key path>": {"values": {name: text or number}, "keys": {subkey: {...same...}}} or null}
"""
import json
import sys

MAX_DEPTH = 3          # deep enough for every key we use
MAX_CHILDREN = 200     # a damaged hive must not produce endless output


def _value(h, v):
    kind, raw = h.value_value(v)
    if kind in (1, 2):                                          # REG_SZ, REG_EXPAND_SZ
        return raw.decode("utf-16-le", "replace").split("\0")[0]
    if kind == 4 and len(raw) >= 4:                             # REG_DWORD
        return int.from_bytes(raw[:4], "little")
    return None                                                 # other types are not needed


def dump(h, node, depth=0):
    values = {}
    for v in h.node_values(node):
        got = _value(h, v)
        if got is not None:
            values[h.value_key(v)] = got
    keys = {}
    if depth < MAX_DEPTH:
        for child in h.node_children(node)[:MAX_CHILDREN]:
            keys[h.node_name(child)] = dump(h, child, depth + 1)
    return {"values": values, "keys": keys}


def find(h, path):
    node = h.root()
    for part in path.split("\\"):
        node = h.node_get_child(node, part)                     # ignores upper/lower case, like Windows
        if node is None:
            return None
    return node


def main(argv):
    import hivex
    h = hivex.Hivex(argv[0])                                    # opened read-only
    out = {}
    for path in argv[1:]:
        node = find(h, path)
        out[path] = None if node is None else dump(h, node)
    print(json.dumps(out))


if __name__ == "__main__":
    main(sys.argv[1:])
