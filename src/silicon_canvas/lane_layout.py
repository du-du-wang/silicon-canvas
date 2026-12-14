"""Straight port assignments in small layered networks with nested ownership.

A narrow tall box can serve independent ports at multiple neighboring heights.
Assign those heights first. Enclose the resulting nodes from the inside out
and reserve the actual heading area. Decline the layout if ownership overlaps,
a connection skips a column, or two paths need the same track.
"""
from __future__ import annotations

from collections import defaultdict
from math import ceil

from . import edge_semantics
from .publication_render import font, wrap_text


def _layers(nodes, edges):
    """Longest-path ranks, with a stable order of siblings inside a column."""
    parents = {key: set() for key in nodes}
    for edge in edges:
        parents[edge["target"]].add(edge["source"])
    rank = {}
    while len(rank) < len(nodes):
        frontier = [key for key in nodes if key not in rank and parents[key].issubset(rank)]
        if not frontier:
            return []
        for key in frontier:
            rank[key] = max((rank[p] + 1 for p in parents[key]), default=0)
    if any(rank[e["target"]] != rank[e["source"]] + 1 for e in edges):
        return []
    columns = [[key for key in nodes if rank[key] == r] for r in range(max(rank.values()) + 1)]
    # Reduce adjacent inversions without changing any edge or group.
    for i, column in enumerate(columns[1:]):
        previous = columns[i]
        column.sort(key=lambda key: sum(previous.index(p) for p in parents[key]) / len(parents[key]))
    return columns


def _intersects(a, b, clearance=0):
    return a[0] < b[2] + clearance and b[0] < a[2] + clearance and a[1] < b[3] + clearance and b[1] < a[3] + clearance


def _enclosures(groups, nodes, boxes, face):
    """Compute real ownership, including one-member domains and parent frames."""
    children = defaultdict(list)
    for group in groups:
        children[group["parent"]].append((group["id"], True))
    for key, obj in nodes.items():
        children[obj["group"]].append((key, False))
    boundaries = []
    def visit(key):
        items = []
        for child, is_group in children[key]:
            if is_group:
                child_box = visit(child)
                if child_box is None:
                    continue
            else:
                child_box = boxes[child]
            if any(_intersects(sibling, child_box, 14) for sibling in items):
                raise ValueError("unrelated scopes are too close")
            items.append(child_box)
        if not items or not key:
            return None
        title = next(g["label"] for g in groups if g["id"] == key)
        left = min(b[0] for b in items) - 28
        top = min(b[1] for b in items) - 87
        right = max(b[2] for b in items) + 28
        bottom = max(b[3] for b in items) + 28
        box = [left, top, right, bottom]
        if face.getlength(title) + 48 > right - left:
            raise ValueError("title exceeds horizontal space")
        boundaries.append({"id": key, "label": title, "box": box, "children": [c for c, g in children[key]
                           if not g or any(b["id"] == c for b in boundaries)],
                           "heading": [left + 24, top + 15]})
        return box
    visit("")
    return boundaries[::-1]


def _tiers(nodes, edges, groups, layers, depth, big, small):
    """Horizontal common resources, one vertical attachment per real peer.

    A row may split into equal runs, or collapse onto a single shared unit.
    Never insert a bus or merge independent connections to achieve this.
    """
    lanes = max(map(len, layers))
    if lanes < 3 or lanes > 6 or any(lanes % len(row) for row in layers):
        return None
    if not any(len(a) != len(b) for a, b in zip(layers, layers[1:])):
        return None
    pitch, margin = 412, 64 + depth * 30
    width = lanes * pitch + 2 * margin
    gap = 105 + depth * 76
    boxes, positions, sizes, texts = {}, {}, {}, {}
    top = 66 + depth * 87
    for row in layers:
        span = (lanes // len(row)) * pitch
        w, h = span - 92, 112 if len(row) == 1 else 140
        for key in row:
            node = nodes[key]
            lines = wrap_text(node["label"], big, w - 44, max_lines=2)
            if not lines:
                return None
            detail = node["detail"].strip()
            extra = [detail] if detail and len(detail) <= 40 and small.getlength(detail) <= w - 44 else []
            texts[key] = {"name_lines": lines, "required_detail_lines": extra, "source_detail": extra}
            h = max(h, 45 + 42 * len(lines) + len(extra) * 34)
        for j, key in enumerate(row):
            x = margin + (j + .5) * span
            positions[key], sizes[key] = [x, top + h / 2], [w, h]
            boxes[key] = [x - w / 2, top, x + w / 2, top + h]
        top += h + gap
    try:
        frames = _enclosures(groups, nodes, boxes, big)
    except ValueError:
        return None
    height = top - gap + 66 + depth * 28
    if height > 2200:
        return None
    # Reserve heading bands before routing. Reject a route through a title
    # or an unrelated frame instead of drawing over it.
    obstacles = []
    for frame in frames:
        x, y = frame["heading"]
        obstacles.append([x - 6, y - 6, x + big.getlength(frame["label"]) + 10, y + 50])
    routes, labels, used, ports = [], [], set(), set()
    for i, edge in enumerate(edges):
        a, b = edge["source"], edge["target"]
        left, right = max(boxes[a][0], boxes[b][0]), min(boxes[a][2], boxes[b][2])
        x, y0, y1 = (left + right) / 2, boxes[a][3] + 2, boxes[b][1] - 2
        if right - left < 84 or (x, y0) in used or not (y0 < y1):
            return None
        if any(_intersects([x - 10, y0, x + 10, y1], box) for box in obstacles):
            return None
        used.add((x, y0))
        ports.update((a, b))
        # Center the label in the open part of this gap, not on a frame.
        edges_y = [f["box"][side] for f in frames for side in (1, 3)
                   if f["box"][0] < x < f["box"][2] and y0 < f["box"][side] < y1]
        free = sorted([y0, y1, *edges_y])
        start, end = max(zip(free, free[1:]), key=lambda pair: pair[1] - pair[0])
        label = edge["label"]
        center = [x, (start + end) / 2]
        if label:
            size = ceil(small.getlength(label))
            if size > pitch / 2 - 52 or end - start < 65:
                return None
            center = [x + 18 + size / 2, (start + end) / 2 - 19]
            region = [x + 12, center[1] - 4, x + 26 + size, center[1] + 43]
            if any(_intersects(region, box) for box in obstacles):
                return None
            labels.append({"text": label, "role": "signal", "source_edge_indices": [i],
                           "at": center, "max_width": size + 16})
        routes.append({**edge, "members": [i], "points": [[x, y0], [x, y1]], "label_at": center,
                       "mode": "forward", "stroke_style": edge_semantics.stroke(edge), "bidirectional": False})
    if ports != set(nodes):
        return None
    return {"positions": positions, "sizes": sizes, "object_text": texts, "width": width, "height": height,
            "initial_node_ids": [], "routes": routes, "labels": labels, "boundaries": frames,
            "reading_direction": "top to bottom, aligned peer columns adjoining shared resources",
            "port_alignment": "shared-tiers", "tiers": layers}


def layered(spec):
    nodes = {n["id"]: n for n in spec["nodes"]}
    edges = spec["edges"]
    if not 2 <= len(nodes) <= 14 or not edges or len(edges) > 20:
        return None
    layers = _layers(nodes, edges)
    if not 2 <= len(layers) <= 6:
        return None
    big, small = font(34), font(27)
    positions, boxes, sizes, texts = {}, {}, {}, {}
    max_rows = max(map(len, layers))
    row_pitch = 292
    depths = {}
    groups = {g["id"]: g for g in spec["groups"]}
    for key, node in nodes.items():
        gid = node["group"]
        depths[key] = 0
        while gid:
            depths[key] += 1
            gid = groups[gid]["parent"]
    tiers = _tiers(nodes, edges, spec["groups"], layers, max(depths.values()), big, small)
    if tiers:
        return tiers
    # Slot coordinates may coincide at a split or join but not on two
    # distinct edges across any one gutter.
    slots = {}
    for layer in layers:
        for i, key in enumerate(layer):
            slots[key] = (i + (max_rows - len(layer)) / 2) * row_pitch + 190 + 88 * max(depths.values())
    ports = defaultdict(list)
    paths = {}
    gutters = []
    for index, column in enumerate(layers[:-1]):
        occupied = []
        next_col = layers[index + 1]
        gap = 222
        for i, edge in enumerate(edges):
            a, b = edge["source"], edge["target"]
            if a not in column:
                continue
            if len(column) == 1:
                y = slots[b]
            elif len(next_col) == 1:
                y = slots[a]
            elif slots[a] == slots[b]:
                y = slots[a]
            else:
                return None
            if any(abs(y - v) < 120 for v in occupied):
                return None
            occupied.append(y)
            paths[i] = y
            ports[a].append(y)
            ports[b].append(y)
            text_width = ceil(small.getlength(edge["label"]))
            if text_width > 390:
                return None
            gap = max(gap, text_width + 88 + 56 * max(depths[a], depths[b]))
        gutters.append(gap)
    x = 100 + 30 * max(depths.values())
    for i, column in enumerate(layers):
        width = max(320, min(418, ceil(max(big.getlength(nodes[k]["label"]) for k in column)) + 74))
        for key in column:
            node = nodes[key]
            lines = wrap_text(node["label"], big, width - 50, max_lines=3)
            if not lines or not ports[key]:
                return None
            detail = node["detail"].strip()
            extra = [detail] if detail and len(detail) <= 40 and small.getlength(detail) <= width - 40 else []
            texts[key] = {"name_lines": lines, "required_detail_lines": extra, "source_detail": extra}
            height = max(162, 58 + 42 * len(lines) + 34 * len(extra), max(ports[key]) - min(ports[key]) + 148)
            y = (min(ports[key]) + max(ports[key])) / 2
            positions[key] = [x + width / 2, y]
            sizes[key] = [width, height]
            boxes[key] = [x, y - height / 2, x + width, y + height / 2]
        x += width + (gutters[i] if i < len(gutters) else 0)
    try:
        frames = _enclosures(spec["groups"], nodes, boxes, big)
    except ValueError:
        return None
    outlines = list(boxes.values()) + [f["box"] for f in frames]
    if min(b[1] for b in outlines) < 32:
        return None
    width = ceil(max(b[2] for b in outlines)) + 92
    height = ceil(max(b[3] for b in outlines)) + 96
    if width > 2900 or height > 2200:
        return None
    labels, routes = [], []
    for i, edge in enumerate(edges):
        a, b = edge["source"], edge["target"]
        y = paths[i]
        left, right = boxes[a][2] + 2, boxes[b][0] - 2
        points = [[left, y], [right, y]]
        center = [(left + right) / 2, y - 58]
        if edge["label"]:
            labels.append({"text": edge["label"], "role": "signal", "source_edge_indices": [i],
                           "at": center, "max_width": right - left - 42})
        routes.append({**edge, "members": [i], "points": points, "label_at": center,
                       "mode": "forward", "stroke_style": edge_semantics.stroke(edge), "bidirectional": False})
    return {"positions": positions, "sizes": sizes, "object_text": texts, "width": width, "height": height,
            "initial_node_ids": [], "routes": routes, "labels": labels, "boundaries": frames,
            "reading_direction": "left to right, independent ports and inside-out ownership frames",
            "port_alignment": "registered-lanes"}
