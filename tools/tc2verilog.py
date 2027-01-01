#!/usr/bin/env python3
"""
tc2verilog.py - export Turing Complete schematics (save version 16) to Verilog.

Every schematic (circuit.data, binary or the JSON form stored in git) becomes one
Verilog module. Custom components become instances of the module generated for
their schematic, so exporting a whole folder yields a complete hierarchy.

This mirrors what the game's own "Export Verilog" does (verilog.nim in the game):
  * one module per schematic; its Input/Output components become ports,
  * one net per group of connected wires; several drivers on a net are OR-ed
    (the game's `wor` / `_or` wires: only switches may share a net),
  * stateful parts (registers, counters, delay lines, RAM) get `clk` and `rst`,
    and so does every module that contains them, directly or through children,
  * component behaviour follows the game's own TC_* Verilog library.
Unlike the game it emits plain expressions instead of instantiating TC_* modules,
so the output is a single self-contained file.

Pin positions are not stored in saves; the table below was worked out from saves
(custom components: an Input/Output at (x, y) inside gives a pin at ceil(x/8), ceil(y/8)).

Usage:
  tc2verilog.py [options] [PATH ...]
      PATH: circuit.data files or folders searched recursively (default: repo root)
  -o OUT.v           write everything to one file (default: stdout)
  --top NAME         only emit NAME (folder name or repo-relative path) and what it uses
  --lib DIR          also search DIR for custom components that PATHs use (repeatable)
  --ram-size BYTES   size of every RAM, e.g. 2^32 (default: the size stored in the save)
  --aligned-ram      treat every RAM access as aligned to its size, so synthesis tools can
                     use RAM blocks. Only for boards that block misaligned accesses.
  --check            only report problems (unknown parts, dangling wires, width clashes)
  --strict           exit with status 1 if any schematic had to be skipped
  -v, --verbose      also print warnings (dangling wires, width clashes)

Schematics that can't be converted (unknown part, custom component not found) are
skipped with an error, and so is everything that uses them.
"""
import argparse
import collections
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tcsave  # noqa: E402

AUTO = -(1 << 63)  # word_size of parts whose width follows their wires
DIR8 = [(1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0), (-1, -1), (0, -1), (1, -1)]

# --------------------------------------------------------------------------
# Pin geometry (rotation 0, +y down).  Width: int, "W" = word_size, "A" = auto
# (take the width of the connected net), or a callable(component) -> int.
# --------------------------------------------------------------------------

def I(name, x, y, w="W"):
    return ("in", name, (x, y), w)


def O(name, x, y, w="W"):
    return ("out", name, (x, y), w)


def _two_in(w="W", ow="W"):
    return [I("in0", -1, -1, w), I("in1", -1, 1, w), O("out", 2, 0, ow)]


def _shift():
    return [I("in", -1, -1), I("amount", -1, 1, 8), O("out", 2, 0)]


def _bits(n, x, top, prefix, kind, w):
    return [(kind, "%s%d" % (prefix, i), (x, top + i), w) for i in range(n)]


# word_size is the width of a part's *output*: the whole joined word for a maker_word,
# but each single piece for a splitter_word (a splitter_word_4 set to 8 takes 32 bits).
def _maker_in_width(n):
    return lambda c: "A" if c["word_size"] == AUTO else max(1, c["word_size"] // n)


def _splitter_in_width(n):
    return lambda c: "A" if c["word_size"] == AUTO else c["word_size"] * n


PINS = {
    "off": [O("out", 1, 0, 1)],
    "on": [O("out", 1, 0, 1)],
    "not_bit": [I("in", -1, 0, 1), O("out", 2, 0, 1)],
    "and_bit": _two_in(1, 1), "nand_bit": _two_in(1, 1), "or_bit": _two_in(1, 1),
    "nor_bit": _two_in(1, 1), "xor_bit": _two_in(1, 1), "xnor_bit": _two_in(1, 1),
    "and_3_bit": [I("in0", -1, -1, 1), I("in1", -1, 0, 1), I("in2", -1, 1, 1), O("out", 2, 0, 1)],
    "or_3_bit": [I("in0", -1, -1, 1), I("in1", -1, 0, 1), I("in2", -1, 1, 1), O("out", 2, 0, 1)],
    "switch_bit": [I("in", -1, 0, 1), I("enable", 0, 1, 1), O("out", 2, 0, 1)],
    "switch_word": [I("in", -1, 0), I("enable", 0, 1, 1), O("out", 2, 0)],
    "not_word": [I("in", -1, 0), O("out", 2, 0)],
    "neg": [I("in", -1, 0), O("out", 2, 0)],
    "and_word": _two_in(), "nand_word": _two_in(), "or_word": _two_in(),
    "nor_word": _two_in(), "xor_word": _two_in(), "xnor_word": _two_in(),
    "add": [I("in0", -1, -1), I("in1", -1, 1), I("cin", 0, -2, 1), O("out", 2, 0), O("cout", 1, 2, 1)],
    "mul": _two_in(), "div": _two_in(), "mod": _two_in(),
    "equal": _two_in("W", 1), "less_u": _two_in("W", 1), "less_s": _two_in("W", 1),
    "lsl": _shift(), "lsr": _shift(), "asr": _shift(), "rol": _shift(), "ror": _shift(),
    "inc": [I("in", -1, 0), O("out", 2, 0)],
    "mux": [I("select", -1, -1, 1), I("in0", -1, 0), I("in1", -1, 1), O("out", 2, 0)],
    "decoder_1": [I("select", -1, 0, 1)] + _bits(2, 1, 0, "out", "out", 1),
    "decoder_2": [I("select", -1, -1, 2)] + _bits(4, 1, -1, "out", "out", 1),
    "decoder_3": [I("select", -1, -2, 3), I("disable", 0, -4, 1)] + _bits(8, 1, -3, "out", "out", 1),
    "maker_bit_2": _bits(2, -1, -1, "in", "in", 1) + [O("out", 1, 0, 2)],
    "maker_bit_4": _bits(4, -1, -1, "in", "in", 1) + [O("out", 1, 0, 4)],
    "maker_bit_8": _bits(8, -1, -3, "in", "in", 1) + [O("out", 1, 0, 8)],
    "splitter_bit_2": [I("in", -1, 0, 2)] + _bits(2, 1, -1, "out", "out", 1),
    "splitter_bit_4": [I("in", -1, 0, 4)] + _bits(4, 1, -1, "out", "out", 1),
    "splitter_bit_8": [I("in", -1, 0, 8)] + _bits(8, 1, -3, "out", "out", 1),
    "maker_word_2": _bits(2, -1, -1, "in", "in", _maker_in_width(2)) + [O("out", 1, 0)],
    "maker_word_4": _bits(4, -1, -1, "in", "in", _maker_in_width(4)) + [O("out", 1, 0)],
    "maker_word_8": _bits(8, -1, -3, "in", "in", _maker_in_width(8)) + [O("out", 1, 0)],
    "splitter_word_2": [I("in", -1, 0, _splitter_in_width(2))] + _bits(2, 1, -1, "out", "out", "W"),
    "splitter_word_4": [I("in", -1, 0, _splitter_in_width(4))] + _bits(4, 1, -1, "out", "out", "W"),
    "splitter_word_8": [I("in", -1, 0, _splitter_in_width(8))] + _bits(8, 1, -3, "out", "out", "W"),
    "concatenator_2": _bits(2, -1, -1, "in", "in", "A") + [O("out", 1, 0, "A")],
    "concatenator_4": _bits(4, -1, -1, "in", "in", "A") + [O("out", 1, 0, "A")],
    "concatenator_8": _bits(8, -1, -3, "in", "in", "A") + [O("out", 1, 0, "A")],
    "constant": [O("out", 3, 0)],
    "static_indexer": [I("in", -2, 0, "A"), O("out", 2, 0)],
    "register_bit": [I("save", -3, -1, 1), I("in", -3, 0, 1), O("out", 3, 0, 1)],
    "register_word": [I("save", -3, -1, 1), I("in", -3, 0), O("out", 3, 0)],
    "time": [O("out", 2, 0)],
    "counter": [I("overwrite", -3, -1, 1), I("value", -3, 0), O("out", 3, 0)],
    "delay_line_bit": [I("in", -3, 0, 1), O("out", 3, 0, 1)],
    "delay_line_word": [I("in", -3, 0), O("out", 3, 0)],
    "load_port": [I("enable", -15, -1, 1), I("address", -15, 0, "A"), O("out", 16, -1)],
    "store_port": [I("enable", -15, -1, 1), I("address", -15, 0, "A"), I("value", -15, 1)],
    "ram": [],
    "cc_input": [O("pin", 3, 0)],
    "cc_output": [I("pin", -3, 0)],
    "level_input_1_pin": [O("pin", 1, 0, 1)],
    "level_output_1_pin": [I("pin", -1, 0, 1)],
    "level_input_word": [O("pin", 3, 0)],
    "level_output_word": [I("pin", -3, 0)],
}

# Left out of the Verilog. Wires driven only by one of these read as 0, so a push_button is
# never pressed and a keyboard (the game's input event part) never has an event waiting. The
# time part reads 0 until the timer is built and tested (todo.md 8e).
IGNORED = {"probe_memory_bit", "probe_memory_word", "probe_wire_bit", "probe_wire_word",
           "screen", "static_value", "push_button", "keyboard", "time"}
CLOCKED = {"register_bit", "register_word", "counter", "delay_line_bit", "delay_line_word", "ram", "time"}
WIDTH_ADAPTS = {"static_indexer", "load_port", "store_port"}  # pins that take any width
PORT_IN = {"cc_input", "level_input_1_pin", "level_input_word"}
PORT_OUT = {"cc_output", "level_output_1_pin", "level_output_word"}


def rotate(off, rot):
    x, y = off
    for _ in range(rot % 4):
        x, y = -y, x
    return x, y


def custom_pin_offset(pos):
    """Where a custom component's pin sits, from its Input/Output component's position."""
    return -(-pos[0] // 8), -(-pos[1] // 8)  # ceil(pos / 8)

# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------

class Schematic:
    def __init__(self, path, data, root):
        self.path, self.d = path, data
        rel = os.path.relpath(os.path.dirname(path), root)
        self.rel = rel.replace(os.sep, "/")
        self.title = os.path.basename(os.path.dirname(path))
        self.custom_id = data["custom_id"]
        self.base_ports = []   # [dir, name, width or "A", component], from prepare_ports


def find_saves(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            for dp, dn, fn in os.walk(p):
                dn[:] = sorted(d for d in dn if not d.startswith("."))
                if "circuit.data" in fn:
                    out.append(os.path.join(dp, "circuit.data"))
        else:
            out.append(p)
    return out


def load(paths, root, lib=False):
    schems = []
    for p in find_saves(paths):
        with open(p, "rb") as f:
            b = f.read()
        s = Schematic(p, tcsave.payload_to_dict(tcsave.any_to_payload(b, p)), root)
        s.lib = lib
        schems.append(s)
    return schems

# --------------------------------------------------------------------------
# Names
# --------------------------------------------------------------------------

def ident(s, fallback="x"):
    s = re.sub(r"[^0-9A-Za-z_]+", "_", s).strip("_")
    if not s:
        s = fallback
    if s[0].isdigit():
        s = "_" + s
    if s.lower() in VERILOG_KEYWORDS:
        s += "_"
    return s


VERILOG_KEYWORDS = set("""always and assign automatic begin buf bufif0 bufif1 case casex casez cell
cmos config deassign default defparam design disable edge else end endcase endconfig endfunction
endgenerate endmodule endprimitive endspecify endtable endtask event for force forever fork function
generate genvar highz0 highz1 if ifnone incdir include initial inout input instance integer join
large liblist library localparam macromodule medium module nand negedge nmos nor noshowcancelled not
notif0 notif1 or output parameter pmos posedge primitive pull0 pull1 pulldown pullup
pulsestyle_onevent pulsestyle_ondetect rcmos real realtime reg release repeat rnmos rpmos rtran
rtranif0 rtranif1 scalared showcancelled signed small specify specparam strong0 strong1 supply0
supply1 table task time tran tranif0 tranif1 tri tri0 tri1 triand trior trireg unsigned use uwire
vectored wait wand weak0 weak1 while wire wor xnor xor logic bit byte int clk rst""".split())


class Names:
    def __init__(self):
        self.used = set()

    def take(self, want):
        name, n = want, 2
        while name.lower() in self.used:
            name = "%s_%d" % (want, n)
            n += 1
        self.used.add(name.lower())
        return name

# --------------------------------------------------------------------------
# Netlist of one schematic
# --------------------------------------------------------------------------

class Problem(Exception):
    pass


class Netlist:
    """Components, pins and nets of one schematic, built for one set of port widths."""

    def __init__(self, sch, ports, by_id, iface, report):
        self.sch, self.ports, self.by_id, self.iface, self.report = sch, ports, by_id, iface, report
        self.port_width = {id(c): w for d, name, w, c in ports}
        self.comps = []   # dicts: c (raw), kind, pins [[dir, name, point, width, net]], child
        self.nets = []    # {"pins": [(ci, pi)], "comment": str}
        self.build()

    # -- geometry ----------------------------------------------------------
    def pins_of(self, c):
        k = c["kind"]
        if k == "custom":
            child = self.by_id.get(c["custom_id"])
            if child is None:
                raise Problem("custom component id %s not found (it lives outside the exported folders? "
                              "copy it in, or pass its folder with --lib)" % c["custom_id"])
            pins = []
            for d, name, width, io in self.iface(child).iface_ports:
                kind = "in" if d == "input" else "out"
                pins.append((kind, name, custom_pin_offset(io["pos"]), width))
            return pins, child
        if k in PINS:
            return PINS[k], None
        raise Problem("component kind '%s' is not supported" % k)

    def build(self):
        d = self.sch.d
        parent = {}

        def find(p):
            while parent.setdefault(p, p) != p:
                parent[p] = parent[parent[p]]
                p = parent[p]
            return p

        def union(a, b):
            parent[find(a)] = find(b)

        wire_ends = collections.Counter()
        end_dirs = collections.defaultdict(list)  # which way each wire leaves its end points
        comments = {}
        for w in d["wires"]:
            x, y = w["start"]
            start = (x, y)
            for dr, n in w["segments"]:
                dx, dy = DIR8[dr]
                x, y = x + dx * n, y + dy * n
            if w["segments"]:
                end_dirs[start].append(w["segments"][0][0])
                end_dirs[(x, y)].append((w["segments"][-1][0] + 4) % 8)
            union(start, (x, y))
            wire_ends[start] += 1
            wire_ends[(x, y)] += 1
            if w["comment"]:
                comments[start] = w["comment"]

        pin_points = collections.defaultdict(list)
        for c in d["components"]:
            k = c["kind"]
            if k in IGNORED:
                continue
            try:
                pins, child = self.pins_of(c)
            except Problem as e:
                self.report(self.sch, "%s at %s: %s" % (c["label"] or k, c["pos"], e))
                continue
            ci = len(self.comps)
            placed = []
            for kind, name, off, width in pins:
                dx, dy = rotate(off, c["rot"])
                pt = (c["pos"][0] + dx, c["pos"][1] + dy)
                if callable(width):
                    width = width(c)
                elif width == "W":
                    width = c["word_size"] if c["word_size"] != AUTO else "A"
                if id(c) in self.port_width:
                    width = self.port_width[id(c)]
                placed.append([kind, name, pt, width])
                pin_points[pt].append((ci, len(placed) - 1))
                find(pt)
            comp = {"c": c, "kind": k, "pins": placed, "child": child, "mod": None}
            if k in PORT_IN or k in PORT_OUT:
                comp["port"] = c["_port"]
            self.comps.append(comp)

        # dangling wire ends: not on a pin and not shared with another wire end
        for pt, n in wire_ends.items():
            if n == 1 and pt not in pin_points:
                self.report(self.sch, "wire end at %s touches no pin" % (pt,), level="warn")

        roots = {}
        for pt in list(parent):
            r = find(pt)
            if r not in roots:
                roots[r] = len(self.nets)
                self.nets.append({"pins": [], "comment": ""})
        for pt, plist in pin_points.items():
            if len(plist) == 1 and pt not in wire_ends:
                continue  # nothing attached: the pin stays unconnected
            net = self.nets[roots[find(pt)]]
            net["pins"] += plist
        for pt, cm in comments.items():
            net = self.nets[roots[find(pt)]]
            net["comment"] = net["comment"] or cm
        for net in self.nets:
            self.drop_passed_over(net, end_dirs)
        self.nets = [n for n in self.nets if n["pins"]]
        for ni, net in enumerate(self.nets):
            for ci, pi in net["pins"]:
                self.comps[ci]["pins"][pi].append(ni)

    def always_on(self, ci, pi):
        """True for an output that always drives its wire (not a switch or a RAM load port)."""
        comp = self.comps[ci]
        kind, name = comp["pins"][pi][:2]
        if kind != "out" or comp["kind"].startswith("switch_") or comp["kind"] == "load_port":
            return False
        return comp["child"] is None or name not in self.iface(comp["child"]).switched

    def drop_passed_over(self, net, end_dirs):
        """The game splits a wire at every pin it crosses, so a wire that only passes over an
        output looks connected to it. When another always-on output already drives the wire, the
        game leaves the crossed one out (seen in game 2026-12-27: CSR register unit, minstreth
        over misa). Otherwise the crossed output does drive the wire."""
        hard = [p for p in net["pins"] if self.always_on(*p)]
        if len(hard) < 2:
            return
        for ci, pi in list(hard):
            name, pt = self.comps[ci]["pins"][pi][1:3]
            dirs = end_dirs[pt]
            if len(dirs) == 2 and (dirs[0] - dirs[1]) % 8 == 4 and len(hard) > 1:
                hard.remove((ci, pi))
                net["pins"].remove((ci, pi))
                self.report(self.sch, "wire passes over output '%s' at %s without connecting"
                            % (name, pt), level="warn")

    # -- widths ------------------------------------------------------------
    def resolve_widths(self):
        """Fill in auto widths ('A') from connected pins, as the game does."""
        for _ in range(len(self.comps) + 2):
            changed = False
            netw = {}
            for ni, net in enumerate(self.nets):
                ws = [self.comps[ci]["pins"][pi][3] for ci, pi in net["pins"]]
                outs = [self.comps[ci]["pins"][pi][3] for ci, pi in net["pins"]
                        if self.comps[ci]["pins"][pi][0] == "out"]
                known = [w for w in outs if w != "A"] or [w for w in ws if w != "A"]
                if known:
                    netw[ni] = max(known)
            for comp in self.comps:
                k = comp["kind"]
                for p in comp["pins"]:
                    if p[3] == "A" and len(p) > 4 and p[4] in netw and (p[0] == "in" or k in PORT_IN):
                        p[3] = netw[p[4]]
                        changed = True
                pins = {p[1]: p for p in comp["pins"]}
                joins = k.startswith("concatenator") or k.startswith("maker_word")
                if joins and pins["out"][3] == "A":
                    for p in comp["pins"]:  # an unconnected concatenator input is 0 bits wide
                        if p[0] == "in" and p[3] == "A" and len(p) < 5 and k.startswith("concatenator"):
                            p[3] = 0
                    ins = [p[3] for p in comp["pins"] if p[0] == "in"]
                    if k.startswith("maker_word"):  # auto maker: every part as wide as the widest
                        known = [w for w in ins if w != "A"]
                        if known:
                            for p in comp["pins"]:
                                if p[0] == "in":
                                    p[3] = max(known)
                            pins["out"][3] = max(known) * len(ins)
                            changed = True
                    elif all(w != "A" for w in ins):
                        pins["out"][3] = sum(ins)
                        changed = True
                if k.startswith("splitter_word") and pins["in"][3] != "A":
                    outs = [p for p in comp["pins"] if p[0] == "out"]
                    for p in outs:
                        if p[3] == "A":
                            p[3] = -(-pins["in"][3] // len(outs))  # ceil: 31 bits -> 4 x 8
                            changed = True
                for p in comp["pins"]:  # auto outputs of word parts follow their inputs
                    if (p[3] == "A" and p[0] == "out" and not joins and not k.startswith("splitter_word")
                            and k != "custom"):
                        ins = [q[3] for q in comp["pins"] if q[0] == "in" and q[3] != "A" and q[1] != "select"
                               and q[1] not in ("enable", "amount", "save", "overwrite", "cin")]
                        if ins:
                            p[3] = max(ins)
                            changed = True
            if not changed:
                break

    def default_widths(self):
        """Pins whose width is still unknown get 1 bit."""
        for comp in self.comps:
            for p in comp["pins"]:
                if p[3] == "A":
                    p[3] = 1
                    if len(p) > 4:
                        self.report(self.sch, "%s at %s: width of pin '%s' could not be inferred, using 1"
                                    % (comp["c"]["label"] or comp["kind"], comp["c"]["pos"], p[1]), level="warn")


def topo_order(schems, report):
    """Children before parents; drop schematics that use themselves."""
    by_id = {s.custom_id: s for s in schems if s.custom_id}
    deps = {}
    for s in schems:
        deps[s] = [by_id[c["custom_id"]] for c in s.d["components"]
                   if c["kind"] == "custom" and c["custom_id"] in by_id]
    order, state = [], {}

    def visit(s, stack):
        if state.get(s) == 2:
            return
        if state.get(s) == 1:
            report(s, "recursive use of custom components: " + " -> ".join(x.title for x in stack))
            return
        state[s] = 1
        for c in deps[s]:
            visit(c, stack + [c])
        state[s] = 2
        order.append(s)

    for s in schems:
        visit(s, [s])
    return order, by_id, deps

# --------------------------------------------------------------------------
# Verilog emission
# --------------------------------------------------------------------------

def vrange(w):
    return "" if w == 1 else "[%d:0] " % (w - 1)


def fit(expr, have, want):
    """Truncate or zero-extend an expression of width `have` to `want`."""
    if have == want:
        return expr
    if want < have:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", expr):
            raise ValueError("can only truncate a plain name, not %r" % expr)
        return "%s[%d:0]" % (expr, want - 1) if want > 1 else "%s[0]" % expr
    return "{%d'b0, %s}" % (want - have, expr)


def const(w, v):
    return "%d'd%d" % (w, v & ((1 << w) - 1))


class Emitter:
    def __init__(self, sch, nl, ram_size=None, aligned_ram=False):
        self.sch, self.nl = sch, nl
        self.aligned_ram = aligned_ram  # RAM accesses never cross their own size
        self.ram_size = ram_size  # overrides the size stored in the save
        self.names = Names()
        self.lines, self.decls = [], []
        self.net_name, self.net_width = {}, {}

    def emit(self):
        sch, nl = self.sch, self.nl
        for p in ("clk", "rst"):
            self.names.take(p)
        for d, name, w, c in nl.ports:
            self.names.take(name)

        # one wire per driven output pin, then one per net
        for ci, comp in enumerate(nl.comps):
            base = ident(comp["c"]["label"] or comp["kind"], comp["kind"])
            comp["name"] = self.names.take("u%d_%s" % (ci, base) if not comp["c"]["label"] else base)
        for ni, net in enumerate(nl.nets):
            drivers = [(ci, pi) for ci, pi in net["pins"] if nl.comps[ci]["pins"][pi][0] == "out"]
            widths = [nl.comps[ci]["pins"][pi][3] for ci, pi in net["pins"]]
            dw = [nl.comps[ci]["pins"][pi][3] for ci, pi in drivers]
            w = max(dw) if dw else max(widths)
            self.net_width[ni] = w
            if len(drivers) > 1:
                kinds = {nl.comps[ci]["kind"] for ci, pi in drivers}
                if not kinds <= {"switch_word", "switch_bit", "custom"}:
                    nl.report(sch, "net %s has %d drivers (%s); OR-ing them"
                              % (self.describe(net), len(drivers), ", ".join(sorted(kinds))), level="warn")
            port = [nl.comps[ci] for ci, pi in net["pins"] if nl.comps[ci]["kind"] in PORT_IN]
            if port and len(drivers) == 1:
                self.net_name[ni] = port[0]["port"]
            else:
                want = ident(net["comment"]) if net["comment"] else "n%d" % ni
                self.net_name[ni] = self.names.take(want)
                self.decls.append("    wire %s%s;" % (vrange(w), self.net_name[ni]))
            net["drivers"] = drivers
            for ci, pi in net["pins"]:
                pin = nl.comps[ci]["pins"][pi]
                if drivers and pin[0] == "in" and pin[3] != w and nl.comps[ci]["kind"] not in WIDTH_ADAPTS:
                    nl.report(sch, "width clash at %s: %d-bit net into %d-bit pin '%s' of %s"
                              % (pin[2], w, pin[3], pin[1], nl.comps[ci]["c"]["label"] or nl.comps[ci]["kind"]),
                              level="warn")

        for ci, comp in enumerate(nl.comps):
            self.emit_component(ci, comp)

        for ni, net in enumerate(nl.nets):
            if self.net_name[ni] in [p[1] for p in nl.ports if p[0] == "input"]:
                continue
            terms = [fit(self.out_name(ci, pi), nl.comps[ci]["pins"][pi][3], self.net_width[ni])
                     for ci, pi in net["drivers"]]
            if not terms:
                terms = [const(self.net_width[ni], 0)]
            self.lines.append("    assign %s = %s;" % (self.net_name[ni], " | ".join(terms)))

        port_comps = {comp["port"]: comp for comp in nl.comps if comp["kind"] in PORT_OUT}
        for d, name, w, c in nl.ports:
            if d == "output":
                self.lines.append("    assign %s = %s;" % (name, self.inp(port_comps[name], "pin")))

    def describe(self, net):
        ci, pi = net["pins"][0]
        comp = self.nl.comps[ci]
        return "at %s" % (comp["pins"][pi][2],)

    def pin(self, comp, name):
        for p in comp["pins"]:
            if p[1] == name:
                return p
        raise KeyError(name)

    def inp(self, comp, name, w=None):
        p = self.pin(comp, name)
        w = w or p[3]
        if len(p) < 5:
            return const(w, 0)
        return fit(self.net_name[p[4]], self.net_width[p[4]], w)

    def out_name(self, ci, pi):
        comp = self.nl.comps[ci]
        if comp["kind"] in PORT_IN:
            return comp["port"]
        return "%s_%s" % (comp["name"], comp["pins"][pi][1])

    def out(self, comp, name, expr, reg=False):
        p = self.pin(comp, name)
        n = "%s_%s" % (comp["name"], name)
        if reg:
            self.decls.append("    reg %s%s;" % (vrange(p[3]), n))
        elif expr is not None:
            self.decls.append("    wire %s%s = %s;" % (vrange(p[3]), n, expr))
        else:
            self.decls.append("    wire %s%s;" % (vrange(p[3]), n))
        return n

    def tmp(self, comp, suffix, width, expr):
        n = "%s_%s" % (comp["name"], suffix)
        self.decls.append("    wire %s%s = %s;" % (vrange(width), n, expr))
        return n

    def emit_component(self, ci, comp):
        k, c = comp["kind"], comp["c"]
        L = self.lines
        o = lambda name, e: self.out(comp, name, e)
        i = lambda name, w=None: self.inp(comp, name, w)
        W = lambda name="out": self.pin(comp, name)[3]
        if k in PORT_IN or k in PORT_OUT:
            return  # ports are declared in the module header
        if k in ("on", "off"):
            o("out", "1'b1" if k == "on" else "1'b0")
        elif k in ("not_bit", "not_word"):
            o("out", "~" + i("in"))
        elif k == "neg":
            o("out", "-" + i("in"))
        elif k == "inc":
            o("out", i("in") + " + 1'b1")
        elif k in ("and_bit", "and_word", "or_bit", "or_word", "xor_bit", "xor_word",
                   "nand_bit", "nand_word", "nor_bit", "nor_word", "xnor_bit", "xnor_word"):
            op = {"and": "&", "or": "|", "xor": "^", "nand": "&", "nor": "|", "xnor": "^"}[k.split("_")[0]]
            e = "%s %s %s" % (i("in0"), op, i("in1"))
            o("out", "~(%s)" % e if k.split("_")[0] in ("nand", "nor", "xnor") else e)
        elif k in ("and_3_bit", "or_3_bit"):
            op = "&" if k.startswith("and") else "|"
            o("out", (" %s " % op).join(i(n) for n in ("in0", "in1", "in2")))
        elif k in ("switch_bit", "switch_word"):
            o("out", "%s ? %s : %s" % (i("enable"), i("in"), const(W(), 0)))
        elif k == "add":
            w = W()
            s = self.tmp(comp, "sum", w + 1, "%s + %s + %s" % (i("in0", w + 1), i("in1", w + 1), i("cin", w + 1)))
            o("out", "%s[%d:0]" % (s, w - 1))
            o("cout", "%s[%d]" % (s, w))
        elif k == "mul":
            o("out", "%s * %s" % (i("in0"), i("in1")))
        elif k == "div":  # as the game's TC_Div: x / 0 = 1
            o("out", "(%s == 0) ? %s : %s / %s" % (i("in1"), const(W(), 1), i("in0"), i("in1")))
        elif k == "mod":
            o("out", "(%s == 0) ? %s : %s %% %s" % (i("in1"), i("in0"), i("in0"), i("in1")))
        elif k == "equal":
            o("out", "%s == %s" % (i("in0"), i("in1")))
        elif k == "less_u":
            o("out", "%s < %s" % (i("in0"), i("in1")))
        elif k == "less_s":
            o("out", "$signed(%s) < $signed(%s)" % (i("in0"), i("in1")))
        elif k in ("lsl", "lsr"):
            w = W()
            o("out", "%s %s (%s %% %d)" % (i("in"), "<<" if k == "lsl" else ">>", i("amount"), w))
        elif k == "asr":
            w = W()
            # both branches signed: one unsigned operand makes the whole ?: unsigned, and >>> logical
            o("out", "(%s < %d) ? ($signed(%s) >>> %s) : $signed({%d{%s[%d]}})"
              % (i("amount"), w, i("in"), i("amount"), w, i("in"), w - 1) if w > 1 else i("in"))
        elif k in ("rol", "ror"):
            w = W()
            a, x = i("amount"), i("in")  # as the game's TC_Rol / TC_Ror: 0 when amount >= width
            l, r = ("<<", ">>") if k == "rol" else (">>", "<<")
            o("out", "(%s < %d) ? ((%s %s %s) | (%s %s (%d - %s))) : %s"
              % (a, w, x, l, a, x, r, w, a, const(w, 0)))
        elif k == "mux":
            o("out", "%s ? %s : %s" % (i("select"), i("in1"), i("in0")))
        elif k.startswith("decoder_"):
            n = int(k[-1])
            en = "~%s" % i("disable") if k == "decoder_3" else None
            for v in range(1 << n):
                e = "%s == %s" % (i("select"), const(n, v))
                o("out%d" % v, "%s & (%s)" % (en, e) if en else e)
        elif k.startswith("maker_") or k.startswith("concatenator_"):
            ins = [p[1] for p in comp["pins"] if p[0] == "in" and p[3] > 0]
            total = sum(self.pin(comp, n)[3] for n in ins)
            cat = "{%s}" % ", ".join(i(n) for n in reversed(ins))
            if total == W():
                o("out", cat)
            else:
                o("out", fit(self.tmp(comp, "cat", total, cat), total, W()))
        elif k.startswith("splitter_"):
            outs = [p for p in comp["pins"] if p[0] == "out"]
            total = sum(p[3] for p in outs)
            src = self.tmp(comp, "in", total, i("in", total))
            lo = 0
            for p in outs:
                o(p[1], "%s[%d:%d]" % (src, lo + p[3] - 1, lo) if total > 1 else src)
                lo += p[3]
        elif k == "constant":
            o("out", const(W(), c["settings"][0] if c["settings"] else 0))
        elif k == "static_indexer":
            off = c["settings"][0] if c["settings"] else 0
            if off >= 1 << 63:
                off -= 1 << 64
            # out = in >> offset (a negative offset shifts left), cut to the output width
            ww = max(W(), self.pin(comp, "in")[3]) + max(0, -off)
            e = "%s >> %d" % (i("in", ww), off) if off >= 0 else "%s << %d" % (i("in", ww), -off)
            o("out", fit(self.tmp(comp, "shifted", ww, e), ww, W()))
        elif k in ("register_bit", "register_word"):
            q = self.out(comp, "out", None, reg=True)
            L.append("    always @(posedge clk or posedge rst)\n"
                     "        if (rst) %s <= %s;\n        else if (%s) %s <= %s;"
                     % (q, const(W(), 0), i("save"), q, i("in")))
        elif k in ("delay_line_bit", "delay_line_word"):
            q = self.out(comp, "out", None, reg=True)
            L.append("    always @(posedge clk or posedge rst)\n"
                     "        if (rst) %s <= %s;\n        else %s <= %s;" % (q, const(W(), 0), q, i("in")))
        elif k == "time":  # the game supplies this; in hardware it counts ticks from reset (mtime)
            q = self.out(comp, "out", None, reg=True)
            L.append("    always @(posedge clk or posedge rst)\n"
                     "        if (rst) %s <= %s;\n        else %s <= %s + %s;"
                     % (q, const(W(), 0), q, q, const(W(), 1)))
        elif k == "counter":
            step = c["settings"][0] if c["settings"] else 1
            q = self.out(comp, "out", None, reg=True)
            nxt = "%s_next" % comp["name"]
            self.decls.append("    reg %s%s;" % (vrange(W()), nxt))
            L.append("    always @(posedge clk or posedge rst)\n"
                     "        if (rst) begin %s <= %s; %s <= %s; end\n"
                     "        else if (%s) begin %s <= %s; %s <= %s + %s; end\n"
                     "        else begin %s <= %s; %s <= %s + %s; end"
                     % (q, const(W(), 0), nxt, const(W(), 0),
                        i("overwrite"), q, i("value"), nxt, i("value"), const(W(), step),
                        q, nxt, nxt, nxt, const(W(), step)))
        elif k == "ram":
            self.emit_ram(ci, comp)
        elif k in ("load_port", "store_port"):
            pass  # emitted with their RAM
        elif k == "custom":
            child = comp["mod"]
            conns = []
            if child.needs_clock:
                conns += [".clk(clk)", ".rst(rst)"]
            for d, name, w, io in child.ports:
                if d == "input":
                    conns.append(".%s(%s)" % (name, i(name)))
                else:
                    conns.append(".%s(%s)" % (name, self.out(comp, name, None)))
            L.append("    %s %s (\n        %s\n    );" % (child.name, comp["name"], ",\n        ".join(conns)))
        else:
            self.nl.report(self.sch, "no Verilog for component kind '%s'" % k)

    def emit_ram(self, ci, ram):
        """RAM block plus the load/store ports stacked on it (byte-addressed, byte order from the RAM).

        Stored as 32-bit words (byte address a is bits 8*(a%4) and up of word a/4): the bounds of a
        2^32-entry byte array overflow 32 bits, which tools reject or silently turn into 2 entries.
        """
        nl = self.nl
        c = ram["c"]
        ports = [p for p in nl.comps if p["kind"] in ("load_port", "store_port")
                 and p.get("ram") is None]
        rams = [x for x in nl.comps if x["kind"] == "ram"]
        for p in ports:
            nearest = min(rams, key=lambda r: abs(r["c"]["pos"][0] - p["c"]["pos"][0])
                          + abs(r["c"]["pos"][1] - p["c"]["pos"][1]))
            p["ram"] = nearest
        mine = [p for p in nl.comps if p.get("ram") is ram]
        size = self.ram_size or max(1, c["buffer_size"])
        aw = max(2, (size - 1).bit_length())
        m = ram["name"]
        little = bool(c.get("little_endian", True))  # the RAM's setting; its ports' flags are unused
        self.decls.append("    localparam %s_ADDR_WIDTH = %d;  // %d bytes" % (m, aw, size))
        self.decls.append("    reg [31:0] %s_mem [0:(1<<(%s_ADDR_WIDTH-2))-1];" % (m, m))
        L = self.lines
        if self.aligned_ram:
            if all(self.port_bytes(p) in (1, 2, 4) for p in mine):
                self.emit_aligned_ports(m, mine, aw, little)
                return
            nl.report(self.sch, "RAM '%s' has a port that isn't 1, 2 or 4 bytes wide; "
                      "--aligned-ram ignored for it" % m, level="warn")
        for p in mine:
            w = p["pins"][-1][3] if p["kind"] == "store_port" else self.pin(p, "out")[3]
            nbytes = max(1, (w + 7) // 8)
            addr = self.inp(p, "address", aw)
            byte_list = ["%s_mem[(%s + %d) >> 2][((%s + %d) & 3)*8 +: 8]" % (m, addr, b, addr, b) for b in range(nbytes)]
            if p["kind"] == "load_port":
                p["name"] = self.names.take(ident(p["c"]["label"] or "load", "load"))
                order = list(reversed(byte_list)) if little else byte_list
                cat = "{%s}" % ", ".join(order)
                if nbytes * 8 != w:
                    cat = fit(self.tmp(p, "bytes", nbytes * 8, cat), nbytes * 8, w)
                # as the game's RAM: a load port outputs 0 while its enable is off
                self.out(p, "out", "%s ? %s : %s" % (self.inp(p, "enable"), cat, const(w, 0)))
            else:
                p["name"] = self.names.take(ident(p["c"]["label"] or "store", "store"))
                val = self.inp(p, "value", nbytes * 8)
                writes = []
                for b in range(nbytes):
                    tgt = byte_list[b] if little else byte_list[nbytes - 1 - b]
                    writes.append("%s <= %s[%d:%d];" % (tgt, val, b * 8 + 7, b * 8))
                L.append("    always @(posedge clk)\n        if (%s) begin\n            %s\n        end"
                         % (self.inp(p, "enable"), "\n            ".join(writes)))

    def port_bytes(self, p):
        w = self.pin(p, "value" if p["kind"] == "store_port" else "out")[3]
        return max(1, (w + 7) // 8)

    def emit_aligned_ports(self, m, ports, aw, little):
        """Load/store ports for --aligned-ram: each access touches a single 32-bit word.

        A load shifts its word down to the addressed byte, so a wide port can still serve a
        narrower load. Stores that share an address become one write port with a byte mask;
        if two of them write the same byte in one tick, the later port wins.
        """
        stores = collections.OrderedDict()  # address expression -> its store ports
        for p in ports:
            n = self.port_bytes(p)
            addr = self.inp(p, "address", aw)
            if p["kind"] == "store_port":
                p["name"] = self.names.take(ident(p["c"]["label"] or "store", "store"))
                stores.setdefault(addr, []).append(p)
                continue
            p["name"] = self.names.take(ident(p["c"]["label"] or "load", "load"))
            w = self.pin(p, "out")[3]
            a = self.tmp(p, "addr", aw, addr)
            word = self.tmp(p, "word", 32, "%s_mem[%s >> 2] >> {%s[1:0], 3'b0}" % (m, a, a))
            order = range(n - 1, -1, -1) if little else range(n)
            data = self.tmp(p, "bytes", n * 8, "{%s}" % ", ".join(
                "%s[%d:%d]" % (word, b * 8 + 7, b * 8) for b in order))
            self.out(p, "out", "%s ? %s : %s" % (self.inp(p, "enable"), fit(data, n * 8, w), const(w, 0)))
        for addr, group in stores.items():
            first = group[0]
            a = self.tmp(first, "addr", aw, addr)
            masks, datas = [], []
            for p in group:
                n = self.port_bytes(p)
                val = self.tmp(p, "val", n * 8, self.inp(p, "value", n * 8))
                order = range(n - 1, -1, -1) if little else range(n)
                data = "{%s}" % ", ".join("%s[%d:%d]" % (val, b * 8 + 7, b * 8) for b in order)
                # repeat narrow data on every lane; the mask picks the lanes written
                datas.append(self.tmp(p, "lanes", 32, "{%d{%s}}" % (4 // n, data)))
                mask = {1: "4'b0001 << %s[1:0]" % a, 2: "4'b0011 << {%s[1], 1'b0}" % a, 4: "4'b1111"}[n]
                masks.append(self.tmp(p, "mask", 4, "%s ? (%s) : 4'b0000" % (self.inp(p, "enable"), mask)))
            we = self.tmp(first, "we", 4, " | ".join(masks))
            lanes = []
            for i in range(3, -1, -1):
                e = "%s[%d:%d]" % (datas[0], i * 8 + 7, i * 8)
                for mask, data in zip(masks[1:], datas[1:]):
                    e = "%s[%d] ? %s[%d:%d] : %s" % (mask, i, data, i * 8 + 7, i * 8, e)
                lanes.append(e)
            wd = self.tmp(first, "wdata", 32, "{%s}" % ", ".join(lanes))
            self.lines.append("    always @(posedge clk) begin\n%s\n    end" % "\n".join(
                "        if (%s[%d]) %s_mem[%s >> 2][%d:%d] <= %s[%d:%d];"
                % (we, i, m, a, i * 8 + 7, i * 8, wd, i * 8 + 7, i * 8) for i in range(4)))

    def text(self, module, needs_clock, note=""):
        ports = []
        if needs_clock:
            ports += ["    input clk", "    input rst"]
        for d, name, w, c in self.nl.ports:
            ports.append("    %s %s%s" % (d, vrange(w), name))
        head = ["// %s%s" % (self.sch.rel, note), "module %s (\n%s\n);" % (module, ",\n".join(ports))]
        return "\n".join(head + self.decls + [""] + self.lines + ["endmodule", ""])

# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------

class Module:
    """One emitted Verilog module: a schematic built for one set of port widths."""

    def __init__(self, name, ports, iface_ports, needs_clock, generic):
        self.name, self.ports, self.needs_clock = name, ports, needs_clock
        self.iface_ports = iface_ports  # ports as a parent sees them ('A' = set per instance)
        self.generic = generic          # input ports whose width each instance decides
        self.switched = set()           # output ports driven only by switches, so they can share a wire


def prepare_ports(sch):
    names = Names()
    ports = []
    ios = [c for c in sch.d["components"] if c["kind"] in PORT_IN or c["kind"] in PORT_OUT]
    ios.sort(key=lambda c: (c["kind"] in PORT_OUT, c["pos"][1], c["pos"][0]))  # top to bottom
    for c in ios:
        d = "input" if c["kind"] in PORT_IN else "output"
        fixed = {"level_input_1_pin": 1, "level_output_1_pin": 1}.get(c["kind"])
        w = fixed or (c["word_size"] if c["word_size"] > 0 else "A")
        if c["kind"] == "cc_output":
            # An output pin takes the width of the wire that drives it. Its word_size is often a
            # stale 8, and settings[0] is the label direction, not a size mode.
            w = "A"
        name = names.take(ident(c["label"], "in" if d == "input" else "out"))
        c["_port"] = name
        ports.append([d, name, w, c])
    sch.base_ports = ports


def export(paths, root, top=None, libs=(), ram_size=None, aligned_ram=False):
    problems = []

    def report(sch, msg, level="error"):
        problems.append((level, sch.rel, msg))

    def errors():
        return sum(1 for p in problems if p[0] == "error")

    schems = load(paths, root)
    seen = {s.custom_id for s in schems}
    for lib in libs:  # extra folders, only used to find custom components
        schems += [s for s in load([lib], root, lib=True) if s.custom_id and s.custom_id not in seen]
        seen |= {s.custom_id for s in schems}
    order, by_id, deps = topo_order(schems, report)
    if top or libs:
        want = [s for s in schems if top in (s.title, s.rel)] if top else [s for s in schems if not s.lib]
        if not want:
            raise SystemExit("no schematic named %r" % top)
        keep, todo = set(), list(want)
        while todo:
            s = todo.pop()
            if s not in keep:
                keep.add(s)
                todo += deps[s]
        order = [s for s in order if s in keep]
    for s in order:
        prepare_ports(s)

    mod_names = Names()
    built, broken, busy, out = {}, {}, set(), []

    def build(s, forced):
        """Module for schematic s with the given widths for its auto-width inputs."""
        key = (id(s), tuple(sorted(forced.items())))
        if key in built:
            return built[key]
        if s in broken or key in busy:
            return None
        busy.add(key)
        try:
            for child in deps[s]:
                if build(child, {}) is None:
                    broken[s] = "uses %s, which was skipped" % child.rel
                    report(s, "skipped: " + broken[s])
                    return None
            ports = [[d, n, forced.get(n, w), c] for d, n, w, c in s.base_ports]
            before = errors()
            nl = Netlist(s, ports, by_id, lambda ch: built[(id(ch), ())], report)
            if errors() > before:
                broken[s] = "it has errors"
                report(s, "skipped: it has errors (see above)")
                return None
            # widths: settle what we can, then give each auto-width custom its own variant
            while True:
                nl.resolve_widths()
                progress = False
                for comp in nl.comps:
                    if comp["kind"] != "custom" or comp["mod"] is not None:
                        continue
                    base = built[(id(comp["child"]), ())]
                    if not base.generic:
                        comp["mod"] = base
                        continue
                    want = {p[1]: p[3] for p in comp["pins"] if p[0] == "in" and p[1] in base.generic}
                    # an input with no wire never gets a width: size it like the widest wired one
                    loose = {p[1] for p in comp["pins"] if p[1] in want and want[p[1]] == "A" and len(p) < 5}
                    known = [w for w in want.values() if w != "A"]
                    if known:
                        want.update((n, max(known)) for n in loose)
                    if any(w == "A" for w in want.values()):
                        continue
                    comp["mod"] = build(comp["child"], want) or base
                    widths = {name: w for d, name, w, io in comp["mod"].ports}
                    for p in comp["pins"]:
                        p[3] = widths[p[1]]
                    progress = True
                if not progress:
                    break
            for comp in nl.comps:
                if comp["kind"] == "custom" and comp["mod"] is None:
                    comp["mod"] = built[(id(comp["child"]), ())]
                    widths = {name: w for d, name, w, io in comp["mod"].ports}
                    for p in comp["pins"]:
                        p[3] = widths[p[1]] if p[3] == "A" else p[3]
            port_pin = {comp["port"]: comp["pins"][0] for comp in nl.comps if "port" in comp}
            generic = {n for d, n, w, c in ports if d == "input" and port_pin[n][3] == "A"} \
                if not forced else set()
            nl.default_widths()
            for p in ports:
                p[2] = port_pin[p[1]][3]
            iface = [(d, n, "A" if generic and w0 == "A" else w, c)
                     for (d, n, w0, c), (_, _, w, _) in zip(s.base_ports, ports)]
            needs_clock = any(comp["kind"] in CLOCKED or (comp["mod"] and comp["mod"].needs_clock)
                              for comp in nl.comps)
            base_name = built[(id(s), ())].name if forced else None
            name = mod_names.take(ident(s.title, "circuit") if not forced else
                                  base_name + "_" + "_".join("%s%d" % kv for kv in sorted(forced.items())))
            mod = Module(name, ports, iface, needs_clock, generic)
            for port, pin in port_pin.items():
                if pin[0] == "in" and len(pin) > 4:
                    drivers = [(ci, pi) for ci, pi in nl.nets[pin[4]]["pins"] if nl.comps[ci]["pins"][pi][0] == "out"]
                    if drivers and not any(nl.always_on(*d) for d in drivers):
                        mod.switched.add(port)
            em = Emitter(s, nl, ram_size, aligned_ram)
            em.emit()
            note = "" if not forced else "  (widths: %s)" % ", ".join(
                "%s=%d" % kv for kv in sorted(forced.items()))
            out.append(em.text(name, needs_clock, note))
            built[key] = mod
            return mod
        finally:
            busy.discard(key)

    for s in order:
        build(s, {})
    if broken:
        out.insert(0, "// Not exported (fix them in the game to include them):\n" + "".join(
            "//   %s: %s\n" % (s.rel, why) for s, why in broken.items()))
    return out, problems


def ram_size_arg(text):
    """Byte count for --ram-size: 4294967296, 0x100000000 or 2^32."""
    m = re.fullmatch(r"2(?:\^|\*\*)(\d{1,2})", text.strip())
    try:
        size = 1 << int(m.group(1)) if m else int(text, 0)
    except ValueError:
        raise argparse.ArgumentTypeError("%r is not a byte count (try 2^32)" % text)
    if not 4 <= size <= 1 << 32 or size & (size - 1):
        raise argparse.ArgumentTypeError("%r is not a power of two from 4 to 2^32 bytes" % text)
    return size


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="*")
    ap.add_argument("-o", "--output")
    ap.add_argument("--top")
    ap.add_argument("--lib", action="append", default=[],
                    help="extra folder searched for custom components used by PATHs")
    ap.add_argument("--ram-size", type=ram_size_arg, metavar="BYTES",
                    help="size of every RAM, e.g. 2^32 (default: the size stored in the save)")
    ap.add_argument("--aligned-ram", action="store_true",
                    help="make RAMs synthesizable as RAM blocks; only for boards that block misaligned accesses")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true", help="also print every warning")
    a = ap.parse_args(argv)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    paths = a.paths or [root]
    modules, problems = export(paths, root, a.top, a.lib, a.ram_size, a.aligned_ram)
    for level, where, msg in problems:
        if level == "error" or a.verbose or a.check:
            print("%s: %s: %s" % (level, where, msg), file=sys.stderr)
    if not a.check:
        text = "// Generated by tools/tc2verilog.py from Turing Complete schematics. Do not edit.\n" \
               "`default_nettype none\n\n" + "\n".join(modules)
        if a.output:
            os.makedirs(os.path.dirname(os.path.abspath(a.output)), exist_ok=True)
            with open(a.output, "w") as f:
                f.write(text)
        else:
            sys.stdout.write(text)
    errors = sum(1 for p in problems if p[0] == "error")
    warns = len(problems) - errors
    print("%d modules, %d errors, %d warnings%s" % (
        sum(1 for m in modules if "endmodule" in m), errors, warns,
        " (-v or --check to list them)" if warns and not (a.verbose or a.check) else ""), file=sys.stderr)
    return 1 if a.strict and errors else 0


if __name__ == "__main__":
    sys.exit(main())
