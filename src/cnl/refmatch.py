"""Resolve renamed components against physical connectivity, without editing either input."""

from collections import Counter, defaultdict

from .model import is_non_polar, normalize_value, ref_prefix, ref_sort_key


def _connections(nets):
    by_ref = defaultdict(list)
    for pins in nets.values():
        for ref, pin in pins:
            by_ref[ref].append(("*" if is_non_polar(ref) else pin, pins))
    return by_ref


def _profile(ref, connections, anchors, subset):
    # Use TEL names for resolved neighbors on both sides. An unbound neighbor
    # contributes only its type and terminal, or nothing in a partial design.
    rows = []
    for pin, pins in connections[ref]:
        neighbors = []
        for other, terminal in pins:
            if other == ref:
                continue
            if other in anchors:
                key = ("ref", anchors[other])
            elif not subset:
                key = ("type", ref_prefix(other))
            else:
                continue
            neighbors.append((*key, "*" if is_non_polar(other) else terminal))
        rows.append((pin, tuple(sorted(neighbors))))
    return ref_prefix(ref), tuple(sorted(rows))


def _neighbors(ref, connections):
    # A module may omit external components, but all its own neighbors must exist.
    return Counter((pin, ref_prefix(other), "*" if is_non_polar(other) else terminal)
                   for pin, pins in connections[ref] for other, terminal in pins if other != ref)


def _narrow(part, candidates, target):
    # Missing TEL values and different library package spellings are common.
    # Specs can break a structural tie, but cannot repair incompatible wiring.
    if len(candidates) > 1 and part.value not in ("", "{Value}", "TBD"):
        compatible = [r for r in candidates if target.parts[r].value in ("", "{Value}", "TBD")
                      or normalize_value(target.parts[r].value) == normalize_value(part.value)]
        candidates = compatible or candidates
    if len(candidates) > 1 and part.footprint not in ("", "UNKNOWN"):
        same = [r for r in candidates if target.parts[r].footprint == part.footprint]
        candidates = same or candidates
    return candidates


def _interchangeable(circuit, nets, refs):
    # Compare actual net identities within ONE board, not just neighbor profiles.
    connections = defaultdict(list)
    for name, pins in nets.items():
        for ref, pin in pins:
            if ref in refs:
                connections[ref].append((name, "*" if is_non_polar(ref) else pin))
    return len({(circuit.parts[r].value, circuit.parts[r].footprint, circuit.parts[r].lcsc,
                 tuple(sorted(connections[r]))) for r in refs}) == 1


def _parallel_groups(design, target, d_nets, t_nets, choices):
    groups = defaultdict(list)
    claims = Counter(dst for options in choices.values() for dst in options)
    for ref, options in choices.items():
        if len(options) > 1:
            groups[tuple(options)].append(ref)
    for targets, sources in groups.items():
        if len(sources) != len(targets) or any(claims[t] != len(sources) for t in targets):
            continue
        if (_interchangeable(design, d_nets, set(sources))
                and _interchangeable(target, t_nets, set(targets))):
            yield sources, targets


def resolve_refs(design, target, d_nets, t_nets, subset, automatic, pairs):
    mapping = {}
    for pair in pairs:
        src, sep, dst = pair.partition("=")
        if not sep or src not in design.parts or dst not in target.parts:
            raise ValueError(f"invalid --map-ref {pair!r}, expected existing CNL_REF=TEL_REF")
        if src in mapping or dst in mapping.values():
            raise ValueError(f"duplicate --map-ref {pair!r}, mapping must be one-to-one")
        if is_non_polar(src) != is_non_polar(dst):
            raise ValueError(f"incompatible terminal rules for {pair}")
        mapping[src] = dst

    if not automatic:
        fixed = (design.parts.keys() & target.parts.keys()) - mapping.keys() - set(mapping.values())
        mapping.update((ref, ref) for ref in fixed)
        return mapping, {}, []

    # A reused reference can describe a different component after annotation.
    # Only explicit bindings are anchors before connectivity is examined.
    left, right = _connections(d_nets), _connections(t_nets)
    if subset:
        required = {r: _neighbors(r, left) for r in design.parts.keys() - mapping.keys()}
        available = {r: _neighbors(r, right) for r in target.parts.keys() - set(mapping.values())}
    while True:
        anchors = {dst: dst for dst in mapping.values()}
        index = defaultdict(list)
        profiles = {}
        for dst in sorted(target.parts.keys() - anchors.keys(), key=ref_sort_key):
            if right[dst]:
                profile = _profile(dst, right, anchors, subset)
                if subset:
                    profiles[dst] = Counter(profile[1])
                index[profile[0] if subset else profile].append(dst)

        choices = {}
        for ref in sorted(design.parts.keys() - mapping.keys(), key=ref_sort_key):
            if not left[ref]:
                choices[ref] = []
                continue
            profile = _profile(ref, left, mapping, subset)
            candidates = index[profile[0] if subset else profile]
            if subset:
                # The target may use additional terminals outside this module.
                rows = Counter(profile[1])
                candidates = [dst for dst in candidates if not rows - profiles[dst]
                              and not required[ref] - available[dst]]
            choices[ref] = _narrow(design.parts[ref], candidates, target)
        # Only bind a singleton when no other singleton claims the same target.
        claims = Counter(opts[0] for opts in choices.values() if len(opts) == 1)
        found = {r: opts[0] for r, opts in choices.items()
                 if len(opts) == 1 and claims[opts[0]] == 1}
        if not found:
            groups = list(_parallel_groups(design, target, d_nets, t_nets, choices))
            for sources, targets in groups:
                # Any permutation yields the same net sets. Never report a physical pairing.
                mapping.update(zip(sources, targets))
            return mapping, choices, groups
        mapping.update(found)
