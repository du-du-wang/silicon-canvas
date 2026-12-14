"""Compare structured visual observations without consulting model confidence."""
from __future__ import annotations

from collections import Counter, defaultdict
import difflib
import re
import unicodedata


def normalize(value):
    """Ignore typesetting whitespace, never numeric signs, case or operators."""
    if value is None:
        return ""
    text = str(value).strip().replace("⊤", "ᵀ")
    text = re.sub(r"\^\{?T\}?|ᵀ", "^T", text)
    text = re.sub(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+)", r"^\1", text)
    text = re.sub(r"([₀₁₂₃₄₅₆₇₈₉₋]+)", r"_\1", text)
    text = re.sub(r"([_^])\{([^{}]+)\}", r"\1\2", text)
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans({"−": "-", "–": "-", "≤": "<=", "≥": ">=", "≠": "!="}))
    return re.sub(r"\s+", "", text).strip("$")


def names(values):
    return [normalize(x) for x in values]


def similar(a, b):
    if min(len(a), len(b)) < 4:
        return False
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.8 or (sorted(a) == sorted(b) and a != b)


def records(seq, field):
    if not isinstance(seq, list) or not all(isinstance(item, dict) for item in seq):
        raise ValueError(f"cold_read.{field} must be a list of objects.")
    return seq


def _resolve_labels(elements, corrections):
    keys = defaultdict(set)
    for element in elements:
        key = normalize(element["label"])
        keys[key].add(element["id"])
        if element.get("owner"):
            keys[normalize(element["owner"]) + "/" + key].add(element["id"])
        for child in element.get("children", []):
            keys[normalize(child)].add(element["id"])
            keys[key + "/" + normalize(child)].add(element["id"])

    def resolve(text):
        key = normalize(text)
        if key not in keys:
            key = corrections.get(key, key)
        # Ambiguous duplicate labels cannot prove a specific endpoint.
        return next(iter(keys[key])) if len(keys[key]) == 1 else None

    return resolve


def compare_edges(elements, expected, observed, issues, corrections):
    """Match a multiset of endpoints, guards, direction and stroke.

    Reserve exact matches before diagnosing damaged parallel links so the
    result does not depend on transcription order.
    """
    resolve = _resolve_labels(elements, corrections)
    remaining = set(range(len(expected)))
    unmatched = []
    correct = 0
    for row in records(observed, "connections"):
        src, dst = resolve(row.get("from")), resolve(row.get("to"))
        seen = f"{row.get('from', '?')} -> {row.get('to', '?')}"
        if src is None or dst is None:
            issues.append({"type": "unresolved_connection", "severity": "major", "seen": seen,
                           "fix": f"Make both ends of {seen} explicit on their exact named parts."})
            continue
        options = []
        for i, edge in enumerate(expected):
            pair = (edge["source_id"], edge["target_id"])
            if (src, dst) != pair and (dst, src) != pair:
                continue
            both = bool(edge.get("bidirectional"))
            reverse = pair != (src, dst) and not both
            direction = both != bool(row.get("bidirectional"))
            label = normalize(edge.get("label")) != normalize(row.get("label"))
            dashed = (edge.get("style") == "dashed") != bool(row.get("dashed"))
            options.append((8 * reverse + 4 * direction + 2 * label + dashed, i, reverse, direction, label, dashed))
        if not options:
            issues.append({"type": "extra_connection", "severity": "major", "seen": seen})
            continue
        unmatched.append((sorted(options), seen, row))
    for options, seen, row in sorted(unmatched, key=lambda x: (x[0][0][0], x[1], str(x[2].get("label")))):
        match = next((option for option in options if option[1] in remaining), None)
        if not match:
            issues.append({"type": "duplicate_connection", "severity": "major", "connection": seen})
            continue
        cost, index, reverse, direction, label, dashed = match
        remaining.remove(index)
        edge = expected[index]
        connection = f"{edge['source']} -> {edge['target']}"
        if not cost:
            correct += 1
            continue
        if reverse:
            issues.append({"type": "reversed_connection", "severity": "major", "connection": connection, "label": edge.get("label", "")})
        if direction:
            both = edge.get("bidirectional")
            issues.append({"type": "missing_arrowhead" if both else "extra_arrowhead", "severity": "major",
                           "seen": seen, "fix": ("Put arrowheads at both ends of " if both else "Use a single forward arrowhead on ") + connection + "."})
        if label:
            issues.append({"type": "wrong_connection_label", "severity": "major", "connection": connection,
                           "expected": edge.get("label", ""), "seen": row.get("label", "")})
        if dashed:
            stroke = "dashed" if edge.get("style") == "dashed" else "solid"
            issues.append({"type": "wrong_stroke", "severity": "major", "connection": connection, "expected": stroke,
                           "fix": f"Use a {stroke} stroke on {connection}."})
    for i in sorted(remaining):
        link = expected[i]
        issues.append({"type": "missing_connection", "severity": "major", "connection": f"{link['source']} -> {link['target']}",
                       "label": link.get("label", ""), "bidirectional": bool(link.get("bidirectional")), "style": link.get("style")})
    return correct


def _indexed(seq, key, field, issues):
    index = {}
    for obj in records(seq, field):
        ident = normalize(obj.get(key))
        if ident in index:
            issues.append({"type": "duplicate_" + field, "severity": "major", "seen": obj.get(key),
                           "fix": f"Show {obj.get(key)} only once in {field}."})
        index[ident] = obj
    return index


def compare_groups(content, read, issues):
    expected = list(content.get("groups", []))
    if "groups" in read or content.get("family"):
        expected += [{"label": e["label"], "members": e["children"]} for e in content["elements"] if e.get("children")]
    if not expected:
        return
    observed = _indexed(read.get("groups", []), "label", "groups", issues)
    for frame in expected:
        group = observed.pop(normalize(frame["label"]), None)
        members = group.get("members", []) if group else []
        if not isinstance(members, list) or Counter(names(frame["members"])) != Counter(names(members)):
            issues.append({"type": "wrong_membership", "severity": "major", "where": frame["label"],
                           "expected": frame["members"], "seen": members,
                           "fix": f"Enclose exactly {', '.join(frame['members'])} in {frame['label']}. Preserve other ownership."})
    for frame in observed.values():
        if frame.get("label") and frame.get("members"):
            issues.append({"type": "extra_group", "severity": "major", "seen": frame["label"],
                           "fix": f"Remove the extra boundary {frame['label']} but keep its legitimate contents."})


def compare_timing(timing, actual, issues):
    if not isinstance(actual, dict) or not isinstance(actual.get("rows"), dict):
        issues.append({"type": "timing_not_read", "severity": "major", "fix": "Make the sampled table legible, with one column per instant."})
        return
    columns = actual.get("columns", [])
    if not isinstance(columns, list) or names(columns) != names(timing["axis"]):
        issues.append({"type": "wrong_timing_axis", "severity": "major", "expected": timing["axis"], "seen": columns,
                       "fix": "Use this exact left-to-right sample order: " + " | ".join(timing["axis"]) + "."})
    rows = {normalize(k): v for k, v in actual["rows"].items()}
    for row in timing["rows"]:
        values = rows.pop(normalize(row["label"]), None)
        expected = " | ".join(row["values"]) or "one sample marker per column"
        if values is None:
            issues.append({"type": "missing_timing_row", "severity": "major", "expected": row["label"],
                           "fix": f"Restore row {row['label']} with {expected}."})
        elif not isinstance(values, list) or (row["values"] and names(values) != names(row["values"])) or (
                not row["values"] and len(values) not in (0, len(timing["axis"]))):
            issues.append({"type": "wrong_timing_values", "severity": "major", "row": row["label"],
                           "expected": expected, "seen": values})
    for extra in rows:
        issues.append({"type": "extra_timing_row", "severity": "major", "seen": extra, "fix": f"Remove the extra row {extra}."})


def compare_tracks(tracks, read, issues):
    observed = _indexed(read.get("tracks", []), "label", "tracks", issues)
    if set(observed) == {normalize(t["label"]) for t in tracks} and list(observed) != names(t["label"] for t in tracks):
        issues.append({"type": "wrong_track_order", "severity": "major",
                       "fix": "Order the strips top-to-bottom: " + ", ".join(row["label"] for row in tracks) + "."})
    for row in tracks:
        entry = observed.pop(normalize(row["label"]), {})
        values = entry.get("values")
        label = row["label"]
        if not isinstance(values, list) or names(values) != names(row["values"]):
            slots = " | ".join(v or "[blank]" for v in row["values"])
            issues.append({"type": "wrong_slots", "severity": "major", "where": label,
                           "expected": row["values"], "seen": values, "fix": f"Set {label} to exactly these slots: {slots}."})
        extent = entry.get("outside", [])
        if not isinstance(extent, list) or any(type(i) is not int for i in extent) or sorted(extent) != row["outside"]:
            positions = [i + 1 for i in row["outside"]]
            rule = f"only positions {positions} outside, counting from 1" if positions else "every slot inside"
            issues.append({"type": "wrong_extent", "severity": "major", "where": label, "expected": row["outside"],
                           "seen": extent, "fix": f"Show {label} with {rule}."})
    for extra in observed:
        issues.append({"type": "extra_track", "severity": "major", "seen": extra, "fix": f"Remove the extra strip {extra}."})


def compare_matrices(elements, observed, issues):
    """Counted grids can contradict perfectly transcribed shape labels."""
    grids = _indexed(observed, "label", "matrices", issues)
    for node in elements:
        grid = grids.get(normalize(node["label"]))
        if not grid:
            continue
        for line in node.get("lines", []):
            match = re.fullmatch(r"(\d+)[x×](\d+)", normalize(line))
            if not match:
                continue
            size = list(map(int, match.groups()))
            counts = [grid.get("rows"), grid.get("columns")]
            if counts != size or any(type(k) is not int for k in counts):
                issues.append({"type": "wrong_matrix_geometry", "severity": "major",
                               "where": node["label"], "expected": size, "seen": counts,
                               "fix": f'Redraw the grid for {node["label"]} with {size[0]} visible rows and {size[1]} columns. Preserve the label.'})


def compare_panels(content, read, issues, corrections):
    observed = _indexed(read.get("panels", []), "label", "panels", issues)
    order = [p["label"] for p in content["panels"]]
    if set(observed) == set(names(order)) and list(observed) != names(order):
        issues.append({"type": "wrong_panel_order", "severity": "major",
                       "fix": "Arrange the complete views in this reading order: " + " | ".join(order) + "."})
    if read.get("connections"):
        issues.append({"type": "cross_panel_link", "severity": "major",
                       "fix": "Remove the links between views. Keep each view's internal paths intact."})
    correct = 0
    for panel in content["panels"]:
        label = panel["label"]
        actual = observed.pop(normalize(label), {})
        if not actual or not isinstance(actual.get("nodes"), list) or Counter(names(actual["nodes"])) != Counter(names(panel["nodes"])):
            issues.append({"type": "wrong_panel", "severity": "major", "where": label,
                           "fix": f"Show {', '.join(panel['nodes'])} together in {label}. {panel['show']}"})
        local = []
        correct += compare_edges(content["elements"], panel["connections"], actual.get("connections", []), local, corrections)
        issues.extend(dict(issue, panel=label) for issue in local)
    for extra in observed:
        issues.append({"type": "extra_panel", "severity": "major", "seen": extra, "fix": f"Remove the extra view {extra}."})
    return correct
