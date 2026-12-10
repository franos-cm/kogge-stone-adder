#!/usr/bin/env python3
"""
DISCLAIMER: made with AI to generate formulas to analyse circuit inputs, outputs, delays, etc.

Generate the complete Group37 ADE outputs CSV from the newest Spectre netlist.

Run from the Kogge-Stone project root: python3 generate_sim_outputs.py
Requires Python 3.6+ and only the standard library.
"""
import argparse
import os
import re
import sys
import tempfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

SEARCH_ROOT = Path("simulation/Group37/schematic_simulations/maestro_single_val")
OUTPUT_CSV = Path("ks_adder_outputs.csv")

FIELDS = ["Name", "Type", "Output", "EvalType", "Plot", "Save", "Spec", "Category"]
def parse_netlist(path):
    source = re.sub(r"\\\s*\n\s*", " ", path.read_text())
    # Spectre escapes punctuation in identifiers; ADE VT paths do not.
    source = re.sub(r"\\([<>-])", r"\1", source)
    subckts = {}
    top = {}
    current = None
    for line in source.splitlines():
        line = line.strip()
        if line.startswith("subckt "):
            _, name, *pins = line.split()
            current = (pins, {})
            subckts[name] = current
        elif line.startswith("ends "):
            current = None
        else:
            m = re.match(r"^(\S+)\s+\(([^()]*)\)\s+(\S+)", line)
            if m:
                name, nets, cell = m.groups()
                (current[1] if current else top)[name] = (cell, nets.split())
    return subckts, top


def classify(name):
    """Category and order hints only; no instance name is required to match."""
    name = name.lower()
    if name.startswith(("prep", "preproc")) or name.startswith("inv_prep"):
        match = re.search(r"(\d+)$", name)
        return "Preproc", (0 if name.startswith("inv_") else 1,
                           int(match[1]) if match else -1, name)
    match = re.match(r"(.+?)_(\d+)_(\d+)(?:_|$)", name)
    if name.startswith("post"):
        match = re.match(r"post_?(\d+)", name)
        return "Postproc", (int(match[1]) if match else 1000000, name)
    if name.startswith(("driver", "load_driver")):
        return "Postproc", (1000001, name)
    if match:
        # Keep the existing ordering for familiar blocks; arbitrary blocks work too.
        kind, stage, index = match.groups()
        rank = {"black": 0, "gray": 1, "inv": 2}.get(kind, 3)
        return "Stage " + str(int(stage)), (rank, int(index), name)
    return "Other", (name,)


def category_order(category):
    if category == "Preproc":
        return (0, 0)
    if category.startswith("Stage "):
        return (1, int(category.split()[1]))
    if category == "Postproc":
        return (2, 0)
    return (3, 0)


def internal_measurements(instances, subckts, external, hierarchy, globals_, reserved_names=()):
    """Enumerate nets, not cell outputs. Every local net gets one measurement.

    Spectre subckt declarations do not encode pin direction. A derived net
    name can identify the source instance/pin, but arbitrary labels cannot.
    In those cases use a common endpoint category, or Other when ambiguous.
    """
    endpoints = defaultdict(list)
    for name, (cell, nets) in instances.items():
        # Primitive or externally defined cells need no pin definitions.
        if cell in subckts:
            pins = subckts[cell][0]
            if len(pins) != len(nets):
                raise ValueError("Pin count mismatch: " + name)
        else:
            pins = [None] * len(nets)
        for index, (pin, net) in enumerate(zip(pins, nets)):
            if net not in external and net not in globals_:
                endpoints[net].append((name, pin, index))

    generated = []
    uncertain = []
    used_names = set(reserved_names)
    for net, connections in sorted(endpoints.items()):
        # Both hyphen and underscore are standard derived-name separators.
        # Compare actual connected terminals rather than guessing output pins.
        sources = [(name, pin, index) for name, pin, index in connections
                   if pin is not None and net in (name + "-" + pin, name + "_" + pin)]
        if len(sources) == 1:
            name, pin, _ = sources[0]
            category, order = classify(name)
            normalized = re.sub(r"^post_?(\d+)$", r"post_\1", name)
            label = normalized + "_" + pin
            # Maintain the previous G-before-P ordering without a cell map.
            pin_order = (pin.lstrip("_").lower(),)
        else:
            categories = {classify(name)[0] for name, _, _ in connections}
            category = next(iter(categories)) if len(categories) == 1 else "Other"
            order = (1000002, net) if category == "Postproc" else (
                (1000002, 0, net) if category != "Other" else (net,))
            label = net
            pin_order = ("",)
        if category == "Other":
            uncertain.append(net)
        # Keep ADE-friendly, unique measurement names even for unusual labels.
        label = "t_" + re.sub(r"[^A-Za-z0-9_]", "_", label)
        unique = label
        suffix = 2
        while unique in used_names:
            unique = "{}_{}".format(label, suffix)
            suffix += 1
        used_names.add(unique)
        generated.append((category_order(category), order, pin_order, net,
                          measurement(unique, "/" + hierarchy + "/" + net, category)))

    if uncertain:
        print("Note: {} net(s) assigned to Other (no unambiguous stage):".format(len(uncertain)))
        for net in uncertain:
            print("  " + net)
    print("Discovered {} distinct internal net(s).".format(len(endpoints)))
    return [item[-1] for item in sorted(generated, key=lambda x: x[:-1])]


TIMING = 'let((w margin arrival threshold) (w = clip({wave} VAR("Tlaunch") VAR("Tstop"))) (threshold = (VAR("VDD") / 2)) (margin = if((value(w VAR("Tstop")) >= threshold) then (w - VAR("Vhigh")) else (VAR("Vlow") - w))) if((ymin(clip(margin (VAR("Tstop") - VAR("Tguard")) VAR("Tstop"))) < 0) then -2 else if(((ymin(w) > threshold) || (ymax(w) < threshold)) then -1 else (arrival = cross(w threshold -1 "either")) if(numberp(arrival) then arrival else -1))))'
SLEW = 'let((w lows highs ts te previous start best) (w = clip({wave} VAR("Tlaunch") VAR("Tstop"))) (lows = cross(w (0.1 * VAR("VDD")) 0 "rising")) (highs = cross(w (0.9 * VAR("VDD")) 0 "rising")) (best = -1) (previous = -1) foreach(te highs (start = -1) foreach(ts lows when((ts <= te) (start = max(start ts)))) when(((start >= 0) && (start > previous)) (best = max(best (te - start)))) (previous = te)) best)'
AVAILABLE = 'let((w bit margin arrival latest weight) (latest = VAR("Tlaunch")) (weight = 1) foreach(w list({waves}) (bit = {bit}) (margin = if((bit == 1) then (w - VAR("Vhigh")) else (VAR("Vlow") - w))) if((ymin(clip(margin (VAR("Tstop") - VAR("Tguard")) VAR("Tstop"))) < 0) then (latest = -1) else when((latest >= 0) (arrival = if((ymin(clip(margin VAR("Tlaunch") VAR("Tstop"))) >= 0) then VAR("Tlaunch") else cross(clip(margin VAR("Tlaunch") VAR("Tstop")) 0 -1 "rising"))) if(numberp(arrival) then (latest = max(latest arrival)) else (latest = -1)))) (weight = (weight * 2))) latest)'
INPUT_BIT = 'if((value(w VAR("Tstop")) >= (VAR("VDD") / 2)) then 1 else 0)'
OUTPUT_BIT = 'mod(floor((calcVal("Expected_sum") / weight)) 2)'
CORRECTNESS = 'if(((calcVal("Input_available") >= 0) && (calcVal("Output_available") >= 0) && (calcVal("Expected_sum") == calcVal("Actual_sum"))) then 1 else 0)'
TOTAL_DELAY = 'if((calcVal("Correctness") == 1) then max(0 (calcVal("Output_available") - calcVal("Input_available"))) else -1)'


def latest_netlist(root):
    """Select by nanosecond modification time, not directory or run number."""
    candidates = []
    for path in root.rglob("input.scs"):
        if path.is_file():
            candidates.append((path.stat().st_mtime_ns, path))
    if not candidates:
        raise ValueError("No input.scs files under {}. Recreate the netlist in ADE first.".format(root))
    # Prefer the temporary ADE staging netlist only when timestamps are tied.
    candidates.sort(key=lambda item: (
        item[0], any(p.startswith(".tmpADEDir") for p in item[1].parts),
        str(item[1])), reverse=True)
    print("Found {} candidate netlist(s):".format(len(candidates)))
    for stamp, path in candidates[:5]:
        print("  {}  {}".format(datetime.fromtimestamp(stamp / 1e9).isoformat(" "), path))
    return candidates[0][1]


def vt(path):
    if any(c in path for c in ('"', '\\', '\n', '\r', ',')):
        raise ValueError("Unsupported character in waveform path: " + path)
    return 'VT("{}")'.format(path)


def row(name, expression, category):
    return dict(zip(FIELDS, [name, "expr", expression, "point", "t", "", "", category]))


def measurement(name, path, category):
    return row(name, TIMING.format(wave=vt(path)), category)


def bit_value(path):
    return 'if((value({} VAR("Tstop")) >= (VAR("VDD") / 2)) then 1 else 0)'.format(vt(path))


def weighted_sum(paths):
    return " + ".join("({} * {})".format(1 << i, bit_value(path))
                      for i, path in enumerate(paths))


def static_outputs(external):
    a = ["/" + external["A<{}>".format(i)] for i in range(16)]
    b = ["/" + external["B<{}>".format(i)] for i in range(16)]
    s = ["/" + external["S<{}>".format(i)] for i in range(16)]
    cin, cout = "/" + external["CIN"], "/" + external["COUT"]
    inputs = [("A{:02d}".format(i), p) for i, p in enumerate(a)] + [
        ("B{:02d}".format(i), p) for i, p in enumerate(b)]
    outputs = [("S{}".format(i), p) for i, p in enumerate(s)] + [("Cout", cout)]
    digital = lambda p: 'awvAnalog2Digital({} nil nil 0.5 nil "centre")'.format(vt(p))
    result = [row(name, digital(p), "Digital Inputs")
              for name, p in [("Cin", cin)] + inputs]
    result += [row(name, digital(p), "Digital Outputs")
               for name, p in [("S{:02d}".format(i), p) for i, p in enumerate(s)] + [("Cout", cout)]]
    result += [row(name + "_analog", vt(p), "Analog Inputs") for name, p in
               [("Cin", cin)] + [("A{}".format(i), p) for i, p in enumerate(a)] +
               [("B{}".format(i), p) for i, p in enumerate(b)]]
    result += [row(name + "_analog", vt(p), "Analog Outputs") for name, p in outputs]
    result += [
        row("Expected_sum", "({} + ({}) + {})".format(weighted_sum(a), weighted_sum(b), bit_value(cin)), "Overview"),
        row("Actual_sum", "({})".format(weighted_sum(s + [cout])), "Overview"),
        row("Input_available", AVAILABLE.format(waves=" ".join(map(vt, a + b + [cin])), bit=INPUT_BIT), "Overview"),
        row("Output_available", AVAILABLE.format(waves=" ".join(map(vt, s + [cout])), bit=OUTPUT_BIT), "Overview"),
        row("Correctness", CORRECTNESS, "Overview"),
        row("Total_delay", TOTAL_DELAY, "Overview"),
    ]
    for name, p in outputs:
        result.append(row("Rise_" + name, SLEW.format(wave=vt(p)), "OutputSlew"))
        result.append(row("Fall_" + name,
                          SLEW.format(wave='(VAR("VDD") - {})'.format(vt(p))), "OutputSlew"))
    for kind in ("Rise", "Fall"):
        result.append(row("Max_" + kind.lower(),
                          "max(" + " ".join('calcVal("{}_{}")'.format(kind, name)
                                             for name, _ in outputs) + ")", "Overview"))
    result += [measurement("t_input_" + name, p, "Inputs")
               for name, p in inputs + [("Cin", cin)]]
    return result, outputs


def regenerate(netlist):
    subckts, top = parse_netlist(netlist)
    ports, instances = subckts["kogge_stone16"]
    matches = [(name, nets) for name, (cell, nets) in top.items() if cell == "kogge_stone16"]
    if len(matches) != 1:
        raise ValueError("Expected exactly one top-level kogge_stone16 instance")
    hierarchy, connections = matches[0]
    if len(ports) != len(connections):
        raise ValueError("Adder port count does not match testbench connection count")
    external = dict(zip(ports, connections))
    result, final_outputs = static_outputs(external)
    # Global rails and formal adder ports are not intermediate signals.
    source = re.sub(r"\\\s*\n\s*", " ", netlist.read_text())
    globals_ = {"0"}
    for line in source.splitlines():
        if line.strip().startswith("global "):
            globals_.update(re.sub(r"\\([<>-])", r"\1", line).split()[1:])
    result.extend(internal_measurements(instances, subckts, external, hierarchy, globals_,
                                        {r["Name"] for r in result} |
                                        {"t_output_" + name for name, _ in final_outputs}))
    result.extend(measurement("t_output_" + name, path, "Outputs")
                  for name, path in final_outputs)

    # Validate that every VT reference is present at the correct hierarchy.
    top_nets = {n for _, nets in top.values() for n in nets}
    internal = {n for _, nets in instances.values() for n in nets}
    for definition in result:
        for path in re.findall(r'VT\("([^"]+)"\)', definition["Output"]):
            if path.startswith("/" + hierarchy + "/"):
                valid = path.split("/", 2)[2] in internal
            else:
                valid = path[1:] in top_nets
            if not valid:
                raise ValueError("Unknown waveform {} in {}".format(path, definition["Name"]))
    if len({r["Name"] for r in result}) != len(result):
        raise ValueError("Duplicate output names")
    if len({re.search(r'VT\("([^"]+)"\)', r["Output"])[1]
            for r in result if r["Name"].startswith("t_")}) != sum(
                r["Name"].startswith("t_") for r in result):
        raise ValueError("Duplicate timing waveforms")
    return result


def write_csv(path, rows):
    # Preserve the exact raw ADE CSV convention, including embedded SKILL quotes.
    lines = [",".join(FIELDS)]
    for definition in rows:
        values = [definition[k] for k in FIELDS]
        if any("," in v or "\n" in v or "\r" in v or v.startswith('"') for v in values):
            raise ValueError("Unexpected CSV delimiter in ADE field")
        lines.append(",".join(values))
    # Atomic replacement: keep the previous CSV intact if generation fails.
    with tempfile.NamedTemporaryFile(mode="w", dir=str(path.parent), delete=False) as f:
        temp = f.name
        try:
            f.write("\n".join(lines) + "\n")
            f.close()
            os.replace(temp, str(path))
        finally:
            if os.path.exists(temp):
                os.unlink(temp)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--netlist", type=Path, help="Override automatic selection")
    parser.add_argument("--search-root", type=Path, default=SEARCH_ROOT)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    args = parser.parse_args()
    try:
        selected = args.netlist if args.netlist else latest_netlist(args.search_root)
        print("\nUsing netlist:", selected)
        print("Modified:", datetime.fromtimestamp(selected.stat().st_mtime).isoformat(" "))
        rows = regenerate(selected)
        write_csv(args.output, rows)
        print("\nCategories:")
        for category, count in Counter(r["Category"] for r in rows).items():
            print("  {}: {}".format(category, count))
        print("\nWrote {} outputs to {}".format(len(rows), args.output))
    except (OSError, KeyError, ValueError) as exc:
        print("ERROR: {}".format(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
