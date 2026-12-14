"""Compact Image Gen prompts built from the compiled figure plan.

The engine's full figure prompt is a detailed contract: it lists every rule the
image must satisfy and is used for review. Image models follow a long list of
negative rules poorly, so the prompt actually sent to the generator is built
here instead:

1. one shared, positively described visual system (palette roles, type, lines);
2. a canvas chosen from the figure's topology, so the content fills the frame;
3. the exact content: elements, groups, connections (and timing rows);
4. at most four hard constraints.

``figure_content`` is also the reference that the review loop compares a cold
read against, so the generator and the reviewer use the same inventory.
"""
from __future__ import annotations

import json
import re
from typing import Any

from . import edge_semantics, visual_evidence, visual_style

VERSION = "GEN2"

# Ratios offered by common image APIs. GPT Image offers 3:2, 1:1 and 2:3;
# Gemini and others also offer the wider/narrower ratios.
CANVASES = [("21:9", 21 / 9), ("16:9", 16 / 9), ("3:2", 3 / 2), ("4:3", 4 / 3),
            ("1:1", 1.0), ("3:4", 3 / 4), ("2:3", 2 / 3)]
GPT_IMAGE_SIZES = [("1536x1024", 1.5), ("1024x1024", 1.0), ("1024x1536", 2 / 3)]
EXPLICIT_ASPECTS = {"16:9": 16 / 9, "4:3": 4 / 3, "1:1": 1.0, "A4": 1 / 1.414}


def _q(text: str) -> str:
    return json.dumps(str(text), ensure_ascii=False)


def _family(fig: dict[str, Any]) -> str:
    if fig.get("render_brief"):
        return "render"
    if fig.get("visual_explanation"):
        return "visual:" + fig["reader_intent"]["form"]
    if fig.get("algorithm_flow_plan"):
        return "algorithm"
    if fig.get("behavior_plan"):
        return "behavior:" + fig["behavior_plan"].get("grammar", "directed-process")
    return "diagram"


# --- content model -----------------------------------------------------------

def figure_content(fig: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Elements, groups and connections the image must show, by visible label."""
    return visual_evidence.enrich(_inventory(fig, spec), fig, spec)


def _inventory(fig: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    family = _family(fig)
    content: dict[str, Any] = {"family": family, "elements": [], "groups": [], "connections": [], "timing": None}
    if family == "algorithm":
        plan = fig["algorithm_flow_plan"]
        names = {}
        for obj in plan["objects"]:
            text = obj.get("text_plan", {})
            lines = [*text.get("mathematical_lines", []), *text.get("axis_lines", [])]
            if text.get("shape_once"):
                lines.append(text["shape_once"])
            names[obj["source_node_id"]] = obj["label"]
            content["elements"].append({"id": obj["source_node_id"], "label": obj["label"], "role": obj.get("role", "operator"),
                                        "lines": [line for line in lines if line], "children": []})
        for group in plan.get("groups", []):
            members = [names[m] for m in group.get("member_node_ids", []) if m in names]
            if members and group.get("label"):
                content["groups"].append({"label": group["label"], "members": members})
        for rel in plan["relations"]:
            content["connections"].append({"source_id": rel["source"], "target_id": rel["target"],
                                           "source": names.get(rel["source"], rel["source"]), "target": names.get(rel["target"], rel["target"]),
                                           "label": rel.get("label", ""), "style": rel.get("display_stroke", "solid")})
        columns = plan.get("composition", {}).get("display_columns", [])
        content["columns"] = [[names[n] for n in column.get("node_ids", []) if n in names] for column in columns]
        return content
    if family.startswith("behavior"):
        plan = fig["behavior_plan"]
        names = {obj["id"]: obj["label"] for obj in plan.get("objects", [])}
        for obj in plan.get("objects", []):
            content["elements"].append({"id": obj["id"], "label": obj["label"], "role": obj.get("kind", "state"), "lines": [], "children": []})
        strokes = {i: route["stroke_style"] for route in plan.get("routes", []) for i in route.get("members", [])}
        for i, rel in enumerate(plan.get("relations", [])):
            stroke = edge_semantics.stroke(rel) if plan.get("grammar") == "directed-process" else "solid"
            content["connections"].append({"source_id": rel["source"], "target_id": rel["target"],
                                           "source": names.get(rel["source"], rel["source"]), "target": names.get(rel["target"], rel["target"]),
                                           "label": rel.get("label", ""), "style": strokes.get(i, stroke)})
        if plan.get("grammar") == "sampled-timing":
            content["timing"] = {"axis": plan.get("axis", []),
                                 "rows": [{"label": row["label"], "values": row.get("values", []), "kind": row.get("kind", "")} for row in plan.get("rows", [])]}
        groups = {}
        for obj in plan.get("objects", []):
            if obj.get("source_group"):
                groups.setdefault(obj["source_group"], []).append(obj["label"])
        labels = {g["id"]: g.get("label", "") for g in spec.get("groups", [])}
        content["groups"] = [{"label": labels.get(gid) or gid, "members": members} for gid, members in groups.items() if labels.get(gid)]
        if plan.get("boundaries"):
            visible = {**names, **labels}
            content["groups"] = [{"label": frame["label"], "members": [visible[key] for key in frame["children"]]}
                                 for frame in plan["boundaries"]]
        return content
    if family == "diagram" or family.startswith("visual:"):
        names = {}
        group_labels = {g["id"]: g.get("label", "") for g in spec.get("groups", [])}
        for node in fig.get("macro_nodes", []):
            children = [child.get("label", "") for child in node.get("children", []) if child.get("label")]
            names[node["id"]] = node["label"]
            for child in node.get("children", []):
                names.setdefault(child.get("id", ""), child.get("label", ""))
            content["elements"].append({"id": node["id"], "label": node["label"], "role": "container" if children else node.get("kind", "other"),
                                        "lines": [], "children": children, "kind": node.get("kind", "other"),
                                        "owner": group_labels.get(node.get("original_group", ""), "")})
        owners = {}
        parents = {g["id"]: g.get("parent", "") for g in spec.get("groups", [])}
        attached = set()
        for node in fig.get("macro_nodes", []):
            child, group = node["label"], node.get("original_group", "")
            while group in group_labels and group:
                label = group_labels[group]
                if label and label != child:
                    owners.setdefault(group, []).append(child)
                    child = label
                if group in attached:
                    break
                attached.add(group)
                group = parents.get(group, "")
        content["groups"] = [{"label": group_labels[g], "members": members} for g, members in owners.items()]
        for edge in fig.get("macro_edges", []):
            content["connections"].append({"source_id": edge["source"], "target_id": edge["target"],
                                           "source": names.get(edge["source"], edge["source"]), "target": names.get(edge["target"], edge["target"]),
                                           "label": edge.get("label", ""), "style": edge.get("stroke_style", "solid"),
                                           "bidirectional": bool(edge.get("bidirectional"))})
        return content
    return content


def allowed_text(content: dict[str, Any], spec: dict[str, Any]) -> list[str]:
    """Every string that may legitimately appear in the image."""
    texts = []
    for element in content["elements"]:
        texts += [element["label"], *element.get("lines", []), *element.get("children", [])]
        if content.get("family") == "algorithm":
            # A labelled dimension brace may repeat a given axis length.
            # Still require the complete shape and check the grid separately.
            for line in element.get("lines", []):
                axes = re.fullmatch(r"\s*(\d+)\s*[x×]\s*(\d+)\s*", line)
                if axes:
                    texts.extend(axes.groups())
    texts += [group["label"] for group in content["groups"]]
    texts += [c["label"] for c in content["connections"] if c.get("label")]
    if content.get("timing"):
        texts += content["timing"]["axis"]
        for row in content["timing"]["rows"]:
            texts += [row["label"], *row["values"]]
    texts += [*content.get("required", spec.get("verbatim_labels", [])), *content.get("optional", [])]
    for row in content.get("tracks", []):
        texts.extend(row["values"])
    texts += [panel["label"] for panel in content.get("panels", [])]
    return [t for t in dict.fromkeys(str(t) for t in texts) if t.strip()]


# --- canvas ------------------------------------------------------------------

def _nearest(ratio: float) -> str:
    return min(CANVASES, key=lambda item: abs(item[1] - ratio) / item[1])[0]


def choose_canvas(fig: dict[str, Any], settings: dict[str, Any], content: dict[str, Any], guide_size: tuple[int, int] | None = None) -> dict[str, Any]:
    requested = settings.get("aspect", "auto")
    auto_chosen = settings.get("automatic_visual_settings", {}).get("requested", {}).get("aspect") == "auto"
    if guide_size and auto_chosen and fig.get("requires_layout_guide"):
        ratio, basis = guide_size[0] / max(1, guide_size[1]), "measured layout guide"
    elif requested in EXPLICIT_ASPECTS:
        ratio, basis = EXPLICIT_ASPECTS[requested], "semantic art direction" if auto_chosen else "user request"
    elif content.get("tracks"):
        ratio, basis = max(0.75, min(2, (len(content["tracks"][0]["values"]) + 1.5) / (len(content["tracks"]) * 1.5 + 0.6))), "aligned slots"
    elif content.get("panels"):
        ratio, basis = (1.75 if len(content["panels"]) <= 3 else 1.35), "registered views"
    elif guide_size:
        ratio, basis = guide_size[0] / max(1, guide_size[1]), "layout guide"
    elif content.get("columns"):
        columns = max(1, len(content["columns"]))
        lanes = max([1, *(len(c) for c in content["columns"])])
        ratio, basis = max(0.6, min(2.6, (columns * 1.25) / (lanes * 0.9 + 0.6))), "dependency columns"
    elif content.get("timing"):
        ratio, basis = max(1.3, min(2.4, (len(content["timing"]["axis"]) + 2) / (len(content["timing"]["rows"]) + 1.5))), "timing table"
    else:
        count = max(1, len(content["elements"]))
        ratio, basis = (1.5 if count <= 8 else 4 / 3), "element count"
    name = _nearest(ratio)
    gpt = min(GPT_IMAGE_SIZES, key=lambda item: abs(item[1] - ratio) / item[1])[0]
    return {"aspect": name, "content_ratio": round(ratio, 2), "basis": basis, "gpt_image_size": gpt}


# --- visual system -----------------------------------------------------------

def visual_system(settings: dict[str, Any], family: str, appearance: str = "") -> str:
    """Give the renderer one specific composition vocabulary per explanation."""
    style = settings.get("style", "paper")
    colors = visual_style.palette(style)
    ink, edge = colors["ink"], visual_style.boundary_color(colors, strong=True)
    dark = re.search(r"\b(?:black|dark|midnight|charcoal) (?:field|background|canvas|theme)|深色(?:底|背景)|黑底", appearance, re.I)
    directed = re.search(r"#[0-9a-f]{6}\b|\b(orange|teal|umber|blue|green|red|cyan|indigo|purple|amber|magenta|coral|slate|pastel|grayscale)\b|[橙绿红黄蓝青紫]色", appearance, re.I)
    if style == "monochrome" or re.search(r"\bmonochrome\b|black[ -]and[ -]white|黑白", appearance, re.I):
        color = "White paper, black type and two gray values. Distinguish roles by silhouette and stroke."
    elif dark:
        color = "Deep graphite field, ivory labels, restrained dark-slate surfaces, a single bright accent. Verify contrast."
    elif directed:
        color = "Respect the directed palette. Use high-contrast lettering, fine outlines and restrained tints. Keep equivalent roles consistent."
    else:
        color = f"White field, {ink} lettering and lines, light {edge} edges. "
        if family == "algorithm":
            color += f"Fill tensors {colors['primary']}, operators {visual_style.role_fill('memory', colors)}, state white."
        elif family.startswith("visual:"):
            color += f"Use {colors['primary']} for continuity, {colors['secondary']} for change and a dotted outline for absence."
        elif family == "behavior:sampled-timing":
            color += f"One {colors['primary']} wash behind decisive samples. Quiet gray rules."
        elif family == "behavior:state-machine":
            color += f"Resting states white, main action {colors['primary']}, exceptional exit {colors['secondary']}."
        else:
            color += (f"Compute {visual_style.role_fill('compute', colors)}, storage {visual_style.role_fill('memory', colors)}, "
                      f"control {visual_style.role_fill('state', colors)}. Leave group interiors and interfaces white.")
    lines = ["Finish like a carefully typeset technical plate. " + color,
             "Use one clear sans, medium names and smaller regular annotations. Align optical centers and baselines. "
             "Give relationships more white space than labels. Keep ink uniform and crisp at document scale."]
    if family == "behavior:sampled-timing":
        lines.append("Make a sampled table with one equal-width column per instant. Align all rows. Center every value. "
                     "Sample markers are instants, not invented clock pulses. Use subtle vertical guides.")
    elif family == "behavior:state-machine":
        lines.append("One matching rounded shape per state. Use an entry stub only for an explicitly listed initial state. "
                     "Give every transition a distinct arrowhead and place its condition on its own path. "
                     "Keep return arcs away from the main progression. Self-loops require an explicit self-transition.")
    elif family in {"visual:comparison", "visual:sequence"}:
        lines.append("Make matched small multiples on one grid. Maintain the same origin, scale, spacing and object identities. "
                     "Keep recurring parts in place and reserve accent ink for the change. Do not draw arrows between views.")
    elif family.startswith("visual:"):
        lines.append("Use shared axes, alignment and white space as the primary encoding. Put labels beside the actual marks. "
                     "Avoid generic flowchart furniture, enclosing cards and decorative connectors.")
    else:
        lines.append("Use direct straight connections between aligned ports. Only turn to clear obstacles or join lanes. "
                     "Keep labels beside paths and small arrowheads touching their exact targets.")
        if family == "algorithm":
            lines.append("Distinguish quantities from actions by shape. Typeset math with true indices. "
                         "Reuse a common length for each shared axis. A transpose swaps height and width. "
                         "Use proportional silhouettes for symbolic shapes. When literal cells are requested, show the exact "
                         "row and column counts with a common square pitch. Reserve the incoming and outgoing edges for "
                         "arrows. Place dimension marks on free edges so a wire never has to wrap around a brace.")
        else:
            lines.append("Use compact unfilled boundaries and quiet headings for ownership. Align repeated units on a common pitch.")
    return "\n".join(lines)


HARD_RULES = [
    "Typeset only the specified artwork text and necessary supplied notation. Omit extra titles, decorative badges and watermarks.",
    "One copy of each stated connection in its specified direction. No extra arrows.",
    "Flat 2D with clean solid fills. No glow, gradients or decorative depth.",
]


def _connection(c):
    arrow = "<->" if c.get("bidirectional") else "->"
    style = " (dashed)" if c.get("style") == "dashed" else ""
    label = f": {_q(c['label'])}" if c.get("label") else ""
    return f"{_q(c['source'])} {arrow} {_q(c['target'])}{label}{style}"


def _content_block(content: dict[str, Any]) -> list[str]:
    out = ["Artwork. Quoted names are exact. Bracketed roles are instructions."]
    panels, tracks = content.get("panels"), content.get("tracks")
    if panels:
        out.append("Use these matched views in reading order. A name repeated in another view is the same resource.")
        for panel in panels:
            out.append(f"- {_q(panel['label'])} with " + ", ".join(_q(s) for s in panel["nodes"]) +
                       ". " + panel["show"])
            out.extend("  " + _connection(c) for c in panel["connections"])
    if tracks:
        out.append("One horizontal strip per row in this order. All rows share the SAME x-coordinates and cell width. "
                   "Each entry gets exactly one slot. Empty entries remain blank. Count positions from 1 at left, without printing indices. "
                   "Label a contiguous region once across its precise span, without repeating the heading under each cell.")
        for row in tracks:
            outside = [i + 1 for i in row["outside"]]
            extent = ("Outside the solid boundary: slots " + ", ".join(map(str, outside)) + ". Use a dashed extension there."
                      if outside else "The solid boundary includes every slot.")
            out.append(f"- {_q(row['label'])} ({len(row['values'])} slots): " +
                       " | ".join(_q(v) if v else "[blank]" for v in row["values"]) + ". " + extent)
    for element in ([] if content.get("timing") or panels else content["elements"]):
        if tracks and any(row["label"] == element["label"] for row in tracks):
            continue
        if element["role"] == "container":
            out.append(f"- [container] {_q(element['label'])} holding " + ", ".join(_q(c) for c in element["children"]))
            continue
        extra = element.get("lines") or []
        role = "region" if content["family"].startswith("visual:") else element.get("role", "block")
        out.append(f"- [{role}] {_q(element['label'])}" + (", also shows " + "; ".join(_q(x) for x in extra) if extra else ""))
    for group in content["groups"]:
        if not panels:
            out.append(f"- Group {_q(group['label'])} encloses: " + ", ".join(_q(m) for m in group["members"]))
    if content.get("initial"):
        out.append("Entry marker to " + ", ".join(_q(x) for x in content["initial"]) + ".")
    if content.get("resets"):
        out.append("Show the reset convention once, compactly: " + " ".join(content["resets"]))
    if content.get("timing"):
        timing = content["timing"]
        out.append("Sample columns: " + " | ".join(timing["axis"]))
        for row in timing["rows"]:
            out.append(f"- row {_q(row['label'])}: " + (" | ".join(row["values"]) if row["values"] else "sample markers only"))
    if content["connections"] and not panels:
        out.append("Connections (from -> to: label):")
        out.extend("- " + _connection(c) for c in content["connections"])
    if content.get("required"):
        out.append("Mandatory exact lettering, integrated once where it belongs: " +
                   ", ".join(_q(s) for s in content["required"]) + ". Repeated values stay in their slots.")
    return out


def _direction(fig, spec, content):
    intent = fig.get("reader_intent", {})
    user = fig.get("visual_contract", {}).get("user_intent", {})
    out = []
    if intent.get("question"):
        out.append("Reader question: " + intent["question"])
    if intent.get("answer") and (intent.get("proof") or intent.get("question")):
        out.append("Make this apparent at a glance: " + intent["answer"])
    if intent.get("form", "auto") != "auto":
        out.append(intent["encoding"])
    for item in intent.get("proof", []):
        out.append(item["fact"].rstrip(".") + ". " + item["show"] if item.get("show") else item["fact"])
    if intent.get("handback") and not content.get("panels"):
        out.append("Keep outbound payload and returning control visually separate. Each return starts at its own cause.")
    layout = fig.get("behavior_plan", {})
    if layout.get("tiers"):
        names = {obj["id"]: obj["label"] for obj in content["elements"]}
        rows = [" / ".join(names[key] for key in row) for row in layout["tiers"]]
        out.append("Top to bottom: " + " | ".join(rows) + ". Keep each shared unit as one continuous band. "
                   "Register parallel units and individual ports on the same vertical axes. Never duplicate a common resource.")
    if intent.get("direction"):
        out.append("Specific art direction overrides defaults: " + intent["direction"])
    if content["family"] == "render":
        return out
    if fig.get("technical_annex"):
        return out
    if spec.get("layout") and (not fig.get("requires_layout_guide") or not intent.get("proof")):
        out.append("Placement within the stated scope: " + spec["layout"][:650])
    details = content.get("details", {})
    listed = {s for n in content["elements"] for s in n.get("lines", [])}
    evidence = [key + " — " + value for key, value in details.items()
                if value not in listed and (content["family"].startswith("visual:") or len(details) <= 6)]
    if evidence and not intent.get("tracks"):
        out.append("Meaning of visible objects: " + " / ".join(evidence))
    if spec.get("annotations") and not content.get("timing"):
        out.append("Source conventions, express compactly where relevant: " + " ".join(spec["annotations"][:5]))
    # Unstructured legacy requests need the user's exact emphasis and visual
    # choices too. Keep long engineering inventories in the review contract.
    description = user.get("description", "").strip()
    if description and not intent.get("direction"):
        if len(description) > 1000:
            hints = re.split(r"(?<=[.!?。！？\n])", description)
            description = " ".join(s for s in hints if re.search(
                r"#[0-9a-f]{3,8}|\b(?:palette|colour|color|background|style|emphasize|highlight|portrait|landscape)\b|配色|背景|强调|高亮|极简|颜色", s, re.I))
        if description and description not in out:
            out.append("Original emphasis within this scope (context only): " + description[:1000])
    refs = fig.get("visual_contract", {}).get("reference_mechanisms", [])
    if refs and not intent.get("direction") and not content["family"].startswith("visual:"):
        out.append(refs[0])
    return visual_evidence.unique(out)


def _render_direction(fig, spec, content, instructions, feedback):
    """Translate the review ledger into a single shot, with no second inventory."""
    brief = fig["render_brief"]
    art = brief["art_direction"]
    visual = content["product"]
    composition = brief["composition_plan"]
    # Older cases and mixed context scenes retain their specialized attachment
    # instructions, including the legal endpoints for each external connection.
    if not fig.get("reader_intent", {}).get("proof") or visual["links"] or composition["detail_view"]["requested"]:
        return "\n".join([*instructions, fig["prompt"]])
    flat = art["projection"] == "flat_2d"
    language = "Chinese" if brief["artwork_language"] == "zh" else "English"
    medium = "a precise orthographic illustration" if flat else "a refined physical product image"
    parts = [f"Create {medium} with Image Gen, {art['canvas']}. The following describes the image, not printed copy.",
             "Subject: " + visual["subject"] + ".", composition["instruction"], *instructions]
    if not flat:
        parts.extend([art["camera"], art["lighting"],
                      "Let broad shapes establish scale before fine texture. Use plausible edge thickness, small bevels and "
                      "roughness contrasts. Preserve one lighting rig, restrained reflections and consistent perspective."])
    parts.append(art["background"])
    if visual["inventory"]:
        parts.append("Visible items, once each in the specified relationship:")
        parts.extend("- " + item["label"] + (": " + ", ".join(item["members"]) if item["members"] else "")
                     for item in visual["inventory"])
    elif visual["parts"]:
        parts.append("Preserve the supplied physical parts: " + ", ".join(visual["parts"]) + ".")
    if visual["mode"] == "assembly":
        parts.append("Keep the supplied membership, scale and order. Preserve alignment between all mating features.")
    if visual["mode"] in {"functional_cutaway", "annotated_context"}:
        parts.append("Apply a single aligned functional overlay. Logical units do not imply physical die boundaries.")
    # An explicit visual choice in the request always wins over studio defaults.
    user = brief["user_intent"]
    request = " ".join(str(user.get(key) or "") for key in ("description", "notes")).strip()
    if request:
        parts.append("Original appearance constraints (context only, override defaults): " + request[:1200])
    if visual["text_free"]:
        parts.append("Leave all surfaces and margins unlettered. No words, logo, guides, graphic overlays or watermark.")
    elif visual["mode"] == "hero":
        parts.append("Keep explanatory copy in the caption outside this frame. " + art["labels"]["policy"])
    else:
        parts.append(f"Use only the listed {language} labels. Fine sans type, legible against clear background. "
                     "Place concise names by their subjects. Anchor each specified leader on a distinct, visible surface. No title or legend.")
    if content["required"]:
        parts.append("The following lettering is mandatory: " + ", ".join(_q(s) for s in content["required"]) + ".")
    if feedback:
        parts.append("Apply the latest change while preserving the supplied product: " + feedback)
    parts.append("One finished image. Keep the frame free from unrelated props, invented specifications and ornamental circuit patterns.")
    return "\n".join(parts)


def compose(fig: dict[str, Any], spec: dict[str, Any], settings: dict[str, Any], *, guide_size: tuple[int, int] | None = None,
            user_notes: str = "", feedback: str = "") -> dict[str, Any]:
    family = _family(fig)
    content = figure_content(fig, spec)
    instructions = _direction(fig, spec, content)
    checks = visual_evidence.source_checks(content, fig, spec)
    result = {"version": VERSION, "family": family, "content": content, "source_checks": checks}
    if family == "render":
        return {**result, "prompt": _render_direction(fig, spec, content, instructions, feedback), "canvas": None}
    canvas = choose_canvas(fig, settings, content, guide_size)
    orientation = "square" if canvas["aspect"] == "1:1" else "landscape" if canvas["content_ratio"] > 1 else "portrait"
    subject = {"algorithm": "an algorithm dataflow figure", "diagram": "an architecture block diagram",
               "visual:mapping": "a position-by-position illustration", "visual:comparison": "a controlled visual comparison",
               "visual:sequence": "a short sequence of registered snapshots", "visual:spatial": "a compact spatial explanation",
               "behavior:state-machine": "a state-machine diagram", "behavior:sampled-timing": "a sampled timing table",
               "behavior:logical-topology": "a logical topology diagram"}.get(family, "a directed process diagram")
    language = {"en": "English", "zh": "Chinese"}.get(settings.get("language", "en"), "English")
    parts = [f"Create {subject} with Image Gen about {spec.get('title') or fig.get('title', '')}. "
             f"Use {language} only for visible words except mandatory literal labels and notation. Keep the title and explanatory prose outside the figure.",
             *instructions]
    if fig.get("requires_layout_guide"):
        parts.append("Image 1 sets the arrangement and endpoints. Keep the groups, counts and route meanings. "
                     "Redraw with professional typography, finish and spacing. Follow the lettering below if the sketch abbreviates it.")
    elif content.get("columns"):
        bands = [" + ".join(_q(x) for x in column) for column in content["columns"] if column]
        parts.append("Left to right: " + " | ".join(bands) + ". Give independent inputs separate lanes and join only at their operator.")
    parts.append(f"Canvas: {canvas['aspect']} {orientation}. Use balanced narrow outer margins. At thumbnail scale the main "
                 "structure must carry the point. Reserve strong contrast for the decisive feature and keep supporting context quiet.")
    if guide_size and fig.get("requires_layout_guide") and guide_size[0] > 2.3 * guide_size[1]:
        parts.append("This is a compact horizontal strip. Fit the frame closely to the strip. Increase the height "
                     "of the units and separate ports vertically if needed. Avoid broad empty bands above and below.")
    parts.append(visual_system(settings, family, " ".join([*instructions, user_notes, feedback])))
    parts += _content_block(content)
    if user_notes.strip():
        parts.append("User appearance request (takes precedence over defaults): " + user_notes.strip())
    if feedback.strip():
        parts.append("Latest revision takes precedence over earlier appearance: " + feedback.strip())
    rules = list(HARD_RULES)
    if not content["connections"]:
        rules[1] = "Leave out arrows. Let aligned marks show correspondence."
    elif content.get("panels"):
        rules[1] = "Keep each view's links local and exact. Leave the gap between views clear."
    parts.append("Rules:\n" + "\n".join("- " + rule for rule in rules))
    return {**result, "prompt": "\n".join(parts), "canvas": canvas}
