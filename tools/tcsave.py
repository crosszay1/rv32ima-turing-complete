#!/usr/bin/env python3
"""
tcsave.py - Turing Complete save files (circuit.data) <-> JSON, plus git integration.

Lossless: converting a save to JSON and back gives a byte-identical payload.
Format follows Stuffe/save_monger (versions/v16.nim, common.nim).
Pure Python 3.6+, no dependencies (includes its own Snappy codec).

Usage:
  tcsave.py install                         set up git in this clone (run once per clone)
  tcsave.py to-json  FILE.data [OUT.json]   convert one file
  tcsave.py to-data  FILE.json [OUT.data]   convert one file
  tcsave.py check    [FILE.data ...]        verify lossless round-trip (default: all in repo)
  tcsave.py validate                        CI check of the JSON stored in git
  tcsave.py fix                             rebuild saves left as JSON text (after a merge conflict)
  tcsave.py clean | smudge                  git filter (stdin -> stdout); git calls these
"""
import json
import os
import subprocess
import sys

SUPPORTED_VERSION = 16

# --------------------------------------------------------------------------
# Snappy (raw block format, as used by supersnappy)
# --------------------------------------------------------------------------

def _read_varint(src, i):
    result = shift = 0
    while True:
        b = src[i]
        i += 1
        result |= (b & 0x7F) << shift
        if b < 0x80:
            return result, i
        shift += 7


def snappy_uncompress(src):
    length, i = _read_varint(src, 0)
    out = bytearray()
    n = len(src)
    while i < n:
        tag = src[i]
        i += 1
        kind = tag & 3
        if kind == 0:  # literal
            ln = tag >> 2
            if ln >= 60:
                extra = ln - 59
                ln = int.from_bytes(src[i:i + extra], "little")
                i += extra
            ln += 1
            out += src[i:i + ln]
            i += ln
            continue
        if kind == 1:
            ln = 4 + ((tag >> 2) & 7)
            off = ((tag >> 5) << 8) | src[i]
            i += 1
        elif kind == 2:
            ln = (tag >> 2) + 1
            off = int.from_bytes(src[i:i + 2], "little")
            i += 2
        else:
            ln = (tag >> 2) + 1
            off = int.from_bytes(src[i:i + 4], "little")
            i += 4
        if off == 0 or off > len(out):
            raise ValueError("corrupt snappy stream")
        start = len(out) - off
        for k in range(ln):  # may overlap, so byte by byte
            out.append(out[start + k])
    if len(out) != length:
        raise ValueError("snappy length mismatch")
    return bytes(out)


def _emit_literal(out, data):
    n = len(data) - 1
    if n < 60:
        out.append(n << 2)
    else:
        nb = (n.bit_length() + 7) // 8
        out.append((59 + nb) << 2)
        out += n.to_bytes(nb, "little")
    out += data


def _emit_copy(out, off, ln):
    while ln > 0:
        chunk = min(ln, 64)
        if ln - chunk < 4 and ln > 64:  # keep remainder >= 4
            chunk = 60
        if 4 <= chunk <= 11 and off < 2048:
            out.append(1 | ((chunk - 4) << 2) | ((off >> 8) << 5))
            out.append(off & 0xFF)
        else:
            out.append(2 | ((chunk - 1) << 2))
            out += off.to_bytes(2, "little")
        ln -= chunk


def snappy_compress(src):
    """Simple greedy LZ77 Snappy encoder (valid raw Snappy output)."""
    out = bytearray()
    n = len(src)
    v, x = n, bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            x.append(b | 0x80)
        else:
            x.append(b)
            break
    out += x
    table = {}
    i = lit = 0
    while i + 4 <= n:
        key = src[i:i + 4]
        cand = table.get(key)
        table[key] = i
        if cand is not None and i - cand <= 0xFFFF:
            if lit < i:
                _emit_literal(out, src[lit:i])
            ln = 4
            while i + ln < n and src[cand + ln] == src[i + ln]:
                ln += 1
            _emit_copy(out, i - cand, ln)
            for j in range(i + 1, min(i + ln, n - 3)):
                table[src[j:j + 4]] = j
            i += ln
            lit = i
        else:
            i += 1
    if lit < n:
        _emit_literal(out, src[lit:n])
    return bytes(out)

# --------------------------------------------------------------------------
# Enums (common.nim)
# --------------------------------------------------------------------------

COMPONENT_KINDS = """none off on not_bit and_bit and_3_bit nand_bit or_bit or_3_bit nor_bit
xor_bit xnor_bit switch_bit delay_line_bit register_bit full_adder maker_bit_8 splitter_bit_8
not_word or_word and_word nand_word nor_word xor_word xnor_word switch_word equal less_u less_s
neg add mul div lsl lsr rol ror asr counter register_word level_output_8_pin level_delay_gate
mux decoder_1 decoder_2 decoder_3 constant splitter_word_2 maker_word_2 clz register_word_config
probe_wire_asm push_button pipelined_load_port load_port delay_line_word store_port ctz
cc_level_output level_gate level_input_1_pin level_input_word level_input_switched
level_input_2_pin level_input_3_pin level_input_4_pin deleted_16 deleted_17 level_output_1_pin
level_output_word level_output_switched deleted_2 deleted_3 level_output_2_pin level_output_3_pin
level_output_4_pin deleted_18 level_output_counter custom cc_input cc_input_buffer cc_output
probe_memory_bit probe_memory_word probe_wire_bit probe_wire_word deleted_20 halt deleted_1
segment_display static_value screen time keyboard static_eval verilog_input verilog_output
maker_word_4 maker_word_8 splitter_word_4 splitter_word_8 static_indexer deleted_7 deleted_8 inc
deleted_19 cc_level_input deleted_9 mod splitter_bit_2 splitter_bit_4 maker_bit_2 maker_bit_4
deleted_10 concatenator_2 concatenator_4 concatenator_8 static_indexer_config ram
delay_line_word_config deleted_11 deleted_12 deleted_13 deleted_14 deleted_15""".split()
KIND_ID = {k: i for i, k in enumerate(COMPONENT_KINDS)}
COM_CUSTOM = KIND_ID["custom"]

INIT_DATA = ["zeroes", "assembler", "punch_card", "file", "hex_editor", "persistent"]
INIT_ID = {k: i for i, k in enumerate(INIT_DATA)}

# --------------------------------------------------------------------------
# Binary reader / writer
# --------------------------------------------------------------------------

class Reader:
    def __init__(self, b):
        self.b, self.i = b, 0

    def _int(self, n, signed):
        v = int.from_bytes(self.b[self.i:self.i + n], "little", signed=signed)
        if self.i + n > len(self.b):
            raise ValueError("unexpected end of data")
        self.i += n
        return v

    u8 = lambda s: s._int(1, False)
    u16 = lambda s: s._int(2, False)
    i16 = lambda s: s._int(2, True)
    u32 = lambda s: s._int(4, False)
    u64 = lambda s: s._int(8, False)
    i64 = lambda s: s._int(8, True)
    bool = lambda s: s.u8() != 0

    def raw(self, n):
        if self.i + n > len(self.b):
            raise ValueError("unexpected end of data")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def string(self):
        return self.raw(self.u16()).decode("utf-8", "surrogateescape")

    def point(self):
        return [self.i16(), self.i16()]


class Writer:
    def __init__(self):
        self.b = bytearray()

    def _int(self, v, n, signed):
        self.b += int(v).to_bytes(n, "little", signed=signed)

    u8 = lambda s, v: s._int(v, 1, False)
    u16 = lambda s, v: s._int(v, 2, False)
    i16 = lambda s, v: s._int(v, 2, True)
    u32 = lambda s, v: s._int(v, 4, False)
    u64 = lambda s, v: s._int(v, 8, False)
    i64 = lambda s, v: s._int(v, 8, True)

    def bool(self, v):
        self.u8(1 if v else 0)

    def raw(self, v):
        self.b += v

    def string(self, s):
        data = s.encode("utf-8", "surrogateescape")
        self.u16(len(data))
        self.b += data

    def point(self, p):
        self.i16(p[0])
        self.i16(p[1])

# --------------------------------------------------------------------------
# v16 payload <-> dict
# --------------------------------------------------------------------------

def _kind_name(idx):
    return COMPONENT_KINDS[idx] if idx < len(COMPONENT_KINDS) else idx


def _read_component(r):
    kind = r.u16()
    c = {"kind": _kind_name(kind), "pos": r.point(), "rot": r.u8(), "id": r.i64(),
         "label": r.string(), "custom_string": r.string()}
    c["settings"] = [r.u64() for _ in range(r.u16())]
    c["buffer_size"] = r.i64()
    c["ui_order"] = r.i16()
    c["word_size"] = r.i64()
    c["immutable"] = r.bool()
    c["cost"] = [r.i64(), r.i64()]  # [gate, delay]; -1 = min gate / min delay variant
    c["little_endian"] = r.bool()
    init = r.u8()
    c["init_data"] = INIT_DATA[init] if init < len(INIT_DATA) else init
    c["linked"] = [{"id": r.i64(), "inner_id": r.i64(), "name": r.string(),
                    "offset": r.i64(), "word_size": r.i64()} for _ in range(r.u16())]
    c["programs"] = [[r.string(), r.string()] for _ in range(r.u16())]
    if kind == COM_CUSTOM:
        c["custom_id"] = r.i64()
        c["custom_word_sizes"] = [[r.i64(), r.i64()] for _ in range(r.u16())]
    return c


def _write_component(w, c):
    kind = c["kind"] if isinstance(c["kind"], int) else KIND_ID[c["kind"]]
    w.u16(kind)
    w.point(c["pos"])
    w.u8(c["rot"])
    w.i64(c["id"])
    w.string(c["label"])
    w.string(c["custom_string"])
    w.u16(len(c["settings"]))
    for s in c["settings"]:
        w.u64(s)
    w.i64(c["buffer_size"])
    w.i16(c["ui_order"])
    w.i64(c["word_size"])
    w.bool(c["immutable"])
    w.i64(c["cost"][0])
    w.i64(c["cost"][1])
    w.bool(c["little_endian"])
    init = c["init_data"]
    w.u8(init if isinstance(init, int) else INIT_ID[init])
    w.u16(len(c["linked"]))
    for l in c["linked"]:
        w.i64(l["id"]); w.i64(l["inner_id"]); w.string(l["name"])
        w.i64(l["offset"]); w.i64(l["word_size"])
    w.u16(len(c["programs"]))
    for k, v in c["programs"]:
        w.string(k); w.string(v)
    if kind == COM_CUSTOM:
        w.i64(c["custom_id"])
        w.u16(len(c["custom_word_sizes"]))
        for a, b in c["custom_word_sizes"]:
            w.i64(a); w.i64(b)


def _read_wire(r):
    wire = {"color": r.u8(), "comment": r.string(), "start": r.point()}
    segs = []
    while True:
        code = r.u16()
        if code & 0x1FFF == 0:
            if code:  # zero length but nonzero direction bits: keep exact
                wire["terminator"] = code
            break
        segs.append([code >> 13, code & 0x1FFF])  # [direction 0-7, length]
    wire["segments"] = segs
    return wire


def _write_wire(w, wire):
    w.u8(wire["color"])
    w.string(wire["comment"])
    w.point(wire["start"])
    for d, ln in wire["segments"]:
        w.u16((d << 13) | ln)
    w.u16(wire.get("terminator", 0))


def payload_to_dict(b):
    r = Reader(b)
    d = {"format": "turing-complete-save", "version": SUPPORTED_VERSION}
    d["custom_id"] = r.i64()
    d["unused_u32"] = r.u32()
    d["gate"] = r.i64()
    d["delay"] = r.i64()
    d["menu_visible"] = r.bool()
    d["clock_speed"] = r.u64()
    d["dependencies"] = [r.i64() for _ in range(r.u16())]
    d["description"] = r.string()
    d["unused_u8"] = r.u8()
    d["architecture_score"] = r.u16()
    d["player_data"] = r.raw(r.u16()).hex()
    d["unused_string"] = r.string()
    if d["custom_id"] != 0:
        d["design"] = [r.raw(16).hex() for _ in range(32)]  # 32x32 4-bit icon, packed
    d["components"] = [_read_component(r) for _ in range(r.i64())]
    d["wires"] = [_read_wire(r) for _ in range(r.i64())]
    if r.i < len(b):
        d["trailing"] = b[r.i:].hex()
    return d


def dict_to_payload(d):
    w = Writer()
    w.i64(d["custom_id"])
    w.u32(d["unused_u32"])
    w.i64(d["gate"])
    w.i64(d["delay"])
    w.bool(d["menu_visible"])
    w.u64(d["clock_speed"])
    w.u16(len(d["dependencies"]))
    for x in d["dependencies"]:
        w.i64(x)
    w.string(d["description"])
    w.u8(d["unused_u8"])
    w.u16(d["architecture_score"])
    pd = bytes.fromhex(d["player_data"])
    w.u16(len(pd))
    w.raw(pd)
    w.string(d["unused_string"])
    if d["custom_id"] != 0:
        for row in d["design"]:
            w.raw(bytes.fromhex(row))
    w.i64(len(d["components"]))
    for c in d["components"]:
        _write_component(w, c)
    w.i64(len(d["wires"]))
    for wire in d["wires"]:
        _write_wire(w, wire)
    if "trailing" in d:
        w.raw(bytes.fromhex(d["trailing"]))
    return bytes(w.b)

# --------------------------------------------------------------------------
# File level
# --------------------------------------------------------------------------

def data_payload(raw):
    if not raw:
        raise ValueError("empty file")
    if raw[0] != SUPPORTED_VERSION:
        raise ValueError("save version %d not supported (only %d)" % (raw[0], SUPPORTED_VERSION))
    return snappy_uncompress(raw[1:])


def payload_to_data(payload):
    return bytes([SUPPORTED_VERSION]) + snappy_compress(payload)


def dumps(d):
    """JSON with one component / wire per line: readable, diffable, mergeable."""
    def j(v):
        return json.dumps(v, ensure_ascii=False, separators=(", ", ": "))
    lines = ["{"]
    keys = list(d)
    for n, k in enumerate(keys):
        comma = "," if n < len(keys) - 1 else ""
        v = d[k]
        if k in ("components", "wires", "design") and v:
            lines.append("  %s: [" % j(k))
            lines += ["    " + j(x) + ("," if m < len(v) - 1 else "") for m, x in enumerate(v)]
            lines.append("  ]" + comma)
        else:
            lines.append("  %s: %s%s" % (j(k), j(v), comma))
    lines.append("}")
    return "\n".join(lines) + "\n"


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json_text_to_dict(f.read(), path)


def read_data(path):
    with open(path, "rb") as f:
        return data_payload(f.read())


def write_bytes(path, b):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(b)
    os.replace(tmp, path)


def to_json(src, dst):
    write_bytes(dst, dumps(payload_to_dict(read_data(src))).encode("utf-8"))


def to_data(src, dst):
    write_bytes(dst, payload_to_data(dict_to_payload(read_json(src))))

# --------------------------------------------------------------------------
# Git integration
#
# .gitattributes marks circuit.data with `filter=tcsave`:
#   clean  (working tree -> repo):  binary save -> canonical JSON
#   smudge (repo -> working tree):  JSON -> binary save
# so the game keeps its binary file while git stores, diffs and merges JSON.
# When a merge conflicts, smudge leaves the conflicted JSON text in circuit.data
# so it can be edited; `fix` (run by the hooks) turns it back into a save.
# --------------------------------------------------------------------------

def git(*args, cwd=None):
    return subprocess.run(["git"] + list(args), cwd=cwd, check=True,
                          stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()


def repo_root():
    return git("rev-parse", "--show-toplevel")


def is_json_text(b):
    return b.lstrip()[:1] in (b"{", b"<")  # "<" = conflict markers at top


def has_conflict_markers(text):
    return any(l.startswith(("<<<<<<< ", ">>>>>>> ")) or l.rstrip() == "=======" for l in text.splitlines())


def json_text_to_dict(text, where="input"):
    if has_conflict_markers(text):
        raise ValueError("%s still contains merge conflict markers - resolve them first" % where)
    d = json.loads(text)
    if d.get("format") != "turing-complete-save":
        raise ValueError("%s is not a tcsave JSON file" % where)
    return d


def any_to_payload(b, where="input"):
    """Accept a binary save or its JSON form; return the raw payload."""
    if is_json_text(b):
        return dict_to_payload(json_text_to_dict(b.decode("utf-8"), where))
    return data_payload(b)


def filter_clean():
    b = sys.stdin.buffer.read()
    if not b:
        return 0
    sys.stdout.buffer.write(dumps(payload_to_dict(any_to_payload(b))).encode("utf-8"))
    return 0


def filter_smudge():
    b = sys.stdin.buffer.read()
    try:
        out = payload_to_data(any_to_payload(b)) if b else b
    except Exception as e:  # noqa - e.g. conflict markers: leave text so it can be edited
        print("tcsave: leaving circuit.data as JSON text (%s)" % e, file=sys.stderr)
        out = b
    sys.stdout.buffer.write(out)
    return 0


def tracked_saves(root):
    return [p for p in git("ls-files", "-z", cwd=root).split("\0")
            if p and os.path.basename(p) == "circuit.data"]


def fix():
    """Rebuild any circuit.data in the working tree that is still JSON text."""
    root = repo_root()
    bad = 0
    for rel in tracked_saves(root):
        p = os.path.join(root, rel)
        try:
            with open(p, "rb") as f:
                b = f.read()
        except OSError:
            continue
        if not b or not is_json_text(b):
            continue
        try:
            write_bytes(p, payload_to_data(any_to_payload(b, rel)))
            # Same content as the index (the filter maps it back to identical JSON);
            # re-adding just refreshes git's cached file size so status stays clean.
            git("add", "--", rel, cwd=root)
            print("tcsave: rebuilt save %s" % rel)
        except Exception as e:  # noqa
            print("tcsave: %s" % e, file=sys.stderr)
            bad += 1
    return 1 if bad else 0


def validate():
    """CI: the JSON stored in git for every circuit.data parses, converts and is canonical."""
    root = repo_root()
    bad = n = 0
    for rel in tracked_saves(root):
        n += 1
        try:
            text = git("cat-file", "blob", "HEAD:" + rel, cwd=root) + "\n"
            payload = dict_to_payload(json_text_to_dict(text, rel))
            if bytes(snappy_uncompress(snappy_compress(payload))) != payload:
                raise ValueError("snappy round-trip failed")
            if dumps(payload_to_dict(payload)) != text:
                raise ValueError("JSON is not in canonical form (was the tcsave filter installed?)")
        except Exception as e:  # noqa
            print("FAIL  %s  %s" % (rel, e))
            bad += 1
    print("%d saves checked, %d problem(s)" % (n, bad))
    return 1 if bad else 0


def check(files):
    if not files:
        root = repo_root()
        files = [os.path.join(dp, f) for dp, dn, fn in os.walk(root)
                 if ".git" not in dp for f in fn if f.endswith(".data")]
    bad = 0
    for p in sorted(files):
        try:
            with open(p, "rb") as f:
                b = f.read()
            if is_json_text(b):
                print("skip  %s  (JSON text, not a save)" % p)
                continue
            payload = data_payload(b)
            d = json.loads(dumps(payload_to_dict(payload)))
            again = dict_to_payload(d)
            rebuilt = data_payload(payload_to_data(again))
            ok, err = again == payload and rebuilt == payload and "trailing" not in d, ""
        except Exception as e:  # noqa
            ok, err = False, str(e)
        bad += not ok
        print("%s  %s  %s" % ("ok  " if ok else "FAIL", p, err))
    print("%d files, %d failed" % (len(files), bad))
    return 1 if bad else 0


def install():
    root = repo_root()
    run = "sh tools/hooks/_run"
    git("config", "filter.tcsave.clean", run + " clean", cwd=root)
    git("config", "filter.tcsave.smudge", run + " smudge", cwd=root)
    git("config", "filter.tcsave.required", "true", cwd=root)
    git("config", "core.hooksPath", "tools/hooks", cwd=root)
    print("git configured: tcsave filter + hooks (tools/hooks)")
    # Re-checkout saves that are still in JSON form (e.g. cloned before install).
    fix()
    # Refresh the index so git notices the filter (no content changes expected).
    subprocess.run(["git", "add", "--renormalize", "--", ":(glob)**/circuit.data"], cwd=root)
    return 0


def main(argv):
    if len(argv) < 2 or argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, args = argv[1], argv[2:]
    if cmd == "to-json":
        to_json(args[0], args[1] if len(args) > 1 else os.path.splitext(args[0])[0] + ".json")
    elif cmd == "to-data":
        to_data(args[0], args[1] if len(args) > 1 else os.path.splitext(args[0])[0] + ".data")
    elif cmd == "clean":
        return filter_clean()
    elif cmd == "smudge":
        return filter_smudge()
    elif cmd == "fix":
        return fix()
    elif cmd == "check":
        return check(args)
    elif cmd == "validate":
        return validate()
    elif cmd == "install":
        return install()
    else:
        print("unknown command: %s" % cmd, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception as e:  # noqa
        print("tcsave: error: %s" % e, file=sys.stderr)
        sys.exit(1)
