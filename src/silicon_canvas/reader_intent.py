"""Decide what the reader must learn before choosing a drawing or dropping detail.

A story is authored by the semantic model in the same response as the source
graph. It points into that graph, never replaces it. Old specifications also
get a reading plan, using existing facts, connectivity and the original brief.
"""
from __future__ import annotations

import copy
import json
import re

from . import edge_semantics

FORMS = {
    "auto": "Choose a medium and an organizing principle from the task.",
    "network": "Expose ownership, branches, and directions at real endpoints.",
    "mapping": "Align corresponding positions on one pitch. The positions carry meaning.",
    "comparison": "Register like objects at the same coordinates in matched views. Highlight only the change.",
    "sequence": "Keep the same resources registered as state or responsibility changes across moments.",
    "spatial": "Show extent, relative position and containment with continuous geometry. Do not replace objects with a chain of boxes.",
}

INSTRUCTIONS = """In the same response include story. First ask what a reader should be able to answer from this image alone. Consider two plausible ways to show it; choose the one which requires less decoding. Give a short question and a one-sentence answer. In proof list 1–5 indispensable observable facts, each paired with a short visual cue. A cue describes what one can see, not a paragraph to print. Use the image language. Keep these grounded in the supplied ledger and disclose illustrative choices in assumptions.
Use focus for node IDs that must be individually recognizable and links for zero-based indices of edges that must be traceable in the MAIN view, including a control, bypass or return if it explains the point. Leave routine context out. For product art use only selected visible relationships, never wires for mere placement. Record the user’s explicit composition, orientation, emphasis and palette in direction. Preserve the distinction between side-by-side and stacked views, and between the order of the panels and the direction of paths inside them. Never invent copy or engineering claims.
Choose form=auto for ordinary architecture, math, states, timing and renders. Use network to retain a precise mechanism. When the explanation is positional, use mapping with tracks for discrete corresponding rows or spatial for continuous geometry. A track names a source node, carries its ordered literal values (empty string for a blank slot), and optionally lists zero-based outside positions beyond its solid boundary. Align columns by index. Use comparison/sequence with panels for matching views of the SAME resources, labeling each moment or alternative and listing only the source nodes and source edge indices present there. Omit inapplicable fields. Do not create fictional physical hardware, numbers, extra matrix cells, or new signal paths for illustration. Do not ask the user for this internal plan.
Work at two reading scales. First plan a silhouette that exposes the main contrast even with labels hidden. Then give each critical connection a precise endpoint. For repeated parallel resources adjoining shared hardware, put peers at equal pitch and give the common resource a span with aligned ports. Use one visual accent to show what matters against quieter context. For comparisons, keep part identity and position fixed. For matrices, check contracted axes and aspect after transpose. Express the decisive difference in story.direction, avoiding brand imitation and ornamental detail. Keep the inventory short enough for document size.
Use image_label_language for every visible name, group, condition, panel, detail and annotation, including renders. In English mode translate the meaning of Chinese prose, keeping only explicitly required literal exceptions, symbols and identifiers unchanged. Keep original-language quotes in evidence only. Never paste captions, surrounding prose or the source request into the artwork."""

def schema():
    string = lambda limit: {"type": "string", "maxLength": limit}
    def array(items, count):
        return {"type": "array", "items": items, "maxItems": count}
    def record(props, required):
        return {"type": "object", "properties": props, "required": required, "additionalProperties": False}
    ids = array(string(64), 50)
    index = {"type": "integer", "minimum": 0}
    links = array(index, 100)
    proof = record({"fact": string(400), "show": string(400)}, ["fact", "show"])
    track = record({"node": string(64), "values": array(string(48), 32),
                    "outside": array(index, 32)}, ["node", "values"])
    panel = record({"label": string(100), "show": string(400), "nodes": ids, "links": links},
                   ["label", "show", "nodes", "links"])
    return record({"question": string(350), "answer": string(500), "direction": string(500),
                   "form": {"enum": list(FORMS)}, "focus": ids, "links": links, "proof": array(proof, 8),
                   "tracks": array(track, 12), "panels": array(panel, 6)}, ["question", "answer", "proof"])


def normalize(raw, spec):
    """Bound optional geometry and reject references that would change the source."""
    if not isinstance(raw, dict):
        raise ValueError("story must be an object")
    def text(obj, key, limit, required=False):
        value = obj.get(key, "")
        if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
            raise ValueError(f"story.{key} must be text up to {limit} characters")
        return value.strip()
    def array(obj, key, limit):
        seq = obj.get(key, [])
        if not isinstance(seq, list) or len(seq) > limit:
            raise ValueError(f"story.{key} must be a list with at most {limit} entries")
        return seq
    def objects(key, limit):
        for value in array(raw, key, limit):
            if not isinstance(value, dict):
                raise ValueError(f"story.{key} entries must be objects")
            yield value
    nodes = {n["id"] for n in spec["nodes"]}
    def refs(obj, key):
        ids = array(obj, key, 50)
        if not all(isinstance(n, str) and n in nodes for n in ids):
            raise ValueError(f"story.{key} must refer to existing node IDs")
        return list(dict.fromkeys(ids))
    def indices(obj, key="links", size=len(spec["edges"])):
        seq = array(obj, key, 100)
        if not all(type(v) is int and 0 <= v < size for v in seq):
            raise ValueError(f"story.{key} must use valid zero-based indices")
        return list(dict.fromkeys(seq))
    form = text(raw, "form", 32) or "auto"
    if form not in FORMS:
        raise ValueError("Unsupported story.form. Use " + ", ".join(FORMS))
    plan = {"form": form, "question": text(raw, "question", 350), "answer": text(raw, "answer", 500),
            "direction": text(raw, "direction", 500), "focus": refs(raw, "focus"), "links": indices(raw),
            "proof": [{"fact": text(f, "fact", 400, True), "show": text(f, "show", 400, True)}
                      for f in objects("proof", 8)],
            "panels": [{"label": text(p, "label", 100, True), "show": text(p, "show", 400, True),
                        "nodes": refs(p, "nodes"), "links": indices(p)} for p in objects("panels", 6)],
            "tracks": []}
    for t in objects("tracks", 12):
        node = text(t, "node", 64, True)
        values = array(t, "values", 32)
        if node not in nodes or not values or not all(isinstance(s, str) and len(s) <= 48 for s in values):
            raise ValueError("Each story track needs an existing node and 1–32 literal strings")
        plan["tracks"].append({"node": node, "values": [s.strip() for s in values],
                               "outside": sorted(indices(t, "outside", len(values)))})
    if plan["tracks"]:
        if plan["panels"] or len({len(t["values"]) for t in plan["tracks"]}) != 1:
            raise ValueError("Use one aligned extent per mapping. Pad absent slots with empty strings.")
        if len({t["node"] for t in plan["tracks"]}) != len(plan["tracks"]):
            raise ValueError("Use a different source node per track")
        plan["form"] = "mapping"
    if plan["panels"]:
        if len({p["label"] for p in plan["panels"]}) != len(plan["panels"]):
            raise ValueError("Use distinct labels for the views")
        if plan["form"] not in ("sequence", "comparison"):
            plan["form"] = "comparison"
        for p in plan["panels"]:
            for i in p["links"]:
                if not {spec["edges"][i]["source"], spec["edges"][i]["target"]} <= set(p["nodes"]):
                    raise ValueError("A panel link must have both endpoints among its nodes")
        if not set(plan["links"]).issubset({i for p in plan["panels"] for i in p["links"]}):
            raise ValueError("Put every priority link in at least one panel")
        if not set(plan["focus"]).issubset({v for p in plan["panels"] for v in p["nodes"]}):
            raise ValueError("Put every focus node in at least one panel")
    return plan


# Cues are relationships and visual tasks, not device names or example titles.
_POSITION = re.compile(r"out[- ]of[- ]bounds|beyond .{0,20}(?:boundar|edge)|straddl|越界|界外|跨.{0,8}边界|"
                       r"slot.by.slot|per[- ]position|corresponding (?:positions|cells)|逐格|逐元素对齐|按位对应", re.I)
_CONTROL = re.compile(r"back.?pressure|flow control|credit|handshake|arbitrat|feedback|return (?:control|signal)|"
                      r"反向|流控|背压|握手|仲裁|反馈|归还|反压|唤醒|回压", re.I)
_EXCLUDE = re.compile(r"data only|payload only|(?:omit|hide|exclude|without|no) (?:all )?(?:feedback|control|return)|"
                      r"只画数据|仅数据|(?:不要|省略|不画|隐藏|忽略|排除)(?:任何|所有)?(?:反馈|反向|控制|返回)", re.I)


def plan(spec, settings, description):
    """Choose a primary explanation without relying on the eventual projection."""
    story = copy.deepcopy(spec.get("story", {}))
    form = story.get("form", "auto")
    body = " ".join([description, settings.get("notes", ""), spec.get("layout", ""), spec["summary"]])
    edges = spec["edges"]
    diagram = settings.get("resolved_representation", "diagram") == "diagram"
    if diagram and form == "auto" and spec["category"] in {"dataflow", "memory", "microarchitecture"}:
        if _POSITION.search(body) and not any(n.get("diagram_role") for n in spec["nodes"]):
            form = "spatial"
    focus = set(story.get("focus", []))
    required = set(story.get("links", []))
    for track in story.get("tracks", []):
        focus.add(track["node"])
    for panel in story.get("panels", []):
        focus.update(panel["nodes"])
        required.update(panel["links"])
    forward = {(e["source"], e["target"]) for e in edges if edge_semantics.stroke(e) == "solid"}
    reverse = {i for i, e in enumerate(edges) if edge_semantics.stroke(e) == "dashed"
               and (e["target"], e["source"]) in forward}
    controls = {i for i, e in enumerate(edges) if e["kind"] in ("control", "feedback")}
    path = settings.get("resolved_scene") == "flow" or spec["category"] in {"dataflow", "pipeline", "microarchitecture"}
    requested = " ".join([description, settings.get("notes", ""), story.get("question", "")])
    # A dense implementation may mention coordination in its inventory without
    # asking for a control drawing. Only infer the emphasis from the request.
    if diagram and path and form in ("auto", "network") and not _EXCLUDE.search(requested) and not story.get("links"):
        if _CONTROL.search(requested):
            required.update(controls)
        if reverse and (len(reverse) >= 2 and len(edges) <= 16 or _CONTROL.search(requested)):
            required.update(reverse)
    for i in required:
        focus.update((edges[i]["source"], edges[i]["target"]))
    focus = [n["id"] for n in spec["nodes"] if n["id"] in focus]
    question = story.get("question", "")
    proof = list(story.get("proof", []))
    if not question and form in ("mapping", "spatial"):
        question = "Which positions belong to each region, and what changes at their corresponding positions?"
    if not question and required & controls and path:
        question = "Which values move forward and which signals allow, block or resume that movement?"
    if not proof and form in ("mapping", "comparison", "sequence", "spatial"):
        proof = [{"fact": v, "show": ""} for v in spec.get("checks", [])]
        if not proof:
            proof = [{"fact": spec["summary"] or description or spec["title"], "show": spec["layout"]}]
    return {"version": "INTENT1", "form": form, "question": question,
            "answer": story.get("answer") or spec["summary"], "proof": proof,
            "focus": focus, "links": sorted(required), "direction": story.get("direction", ""),
            "tracks": story.get("tracks", []), "panels": story.get("panels", []),
            "handback": bool(required & controls and forward and path),
            "encoding": FORMS[form]}


def visual_primary(spec, intent):
    """Spatial evidence, e.g. an extent or a pair of snapshots, *is* the topology."""
    form = intent["form"]
    ids = [n["id"] for n in spec["nodes"]]
    indices = list(range(len(spec["edges"])))
    if intent["panels"]:
        ids = [key for key in ids if key in intent["focus"]]
        indices = sorted({i for p in intent["panels"] for i in p["links"]})
    return exact_view(spec, intent, form, ids, indices, visual=True)


def exact_view(spec, intent, name, ids, indices, *, visual=False):
    """Keep visible endpoints distinct. Retain unselected relations in the annex."""
    nodes = [{**n, "members": [n["id"]], "original_group": n["group"], "children": []}
             for n in spec["nodes"] if n["id"] in ids]
    edges = [{**spec["edges"][i], "id": "r" + str(i), "members": [i]} for i in indices]
    question = intent["question"] or "How do the highlighted relationships work?"
    return {"id": name, "title": spec["title"], "summary": intent["answer"], "kind": "overview",
            "abstract": True, "primary": True, "technical_annex": False, "view_type": name, "view_role": name,
            "macro_nodes": nodes, "macro_edges": edges, "node_ids": ids, "edge_indices": indices,
            "source_edge_indices": indices, "context_nodes": [], "visual_explanation": visual,
            "projection": {"source_node_to_macro": {k: k for k in ids}, "ownership_unchanged": True,
                           "internal_edges": [], "deferred_edges": [
                               {"index": i, "reason": "Separate source context"} for i in range(len(spec["edges"])) if i not in indices],
                           "meaning": "Source objects retain identity across appearances. Spatial alignment can express a dependency."},
            "design_contract": {"grammar": name, "scope": "reader-selected source relationships", "question": question,
                                "claim": intent["answer"], "target_width_mm": 160, "body_pt": 9, "signal_pt": 8.5}}


def protect_scope(spec, intent, primary):
    """A compact but incomplete overview loses to an exact, traceable view."""
    if not (intent["focus"] or intent["links"]):
        return primary
    if primary and (primary.get("semantic_grammar") or primary.get("algorithm_flow_plan")
                    or primary.get("visual_explanation") or primary.get("representation") in {"product_render", "system_illustration"}):
        return primary
    if primary and intent["form"] != "network":
        shown = {n["id"] for n in primary.get("macro_nodes", [])}
        paths = {i for edge in primary.get("macro_edges", []) for i in edge.get("members", [])
                 if len(edge.get("members", [])) == 1}
        if shown.issuperset(intent["focus"]) and paths.issuperset(intent["links"]):
            return primary
    ids = [n["id"] for n in spec["nodes"]]
    indices = list(range(len(spec["edges"])))
    # On a busy source preserve the focus and paths explicitly requested by the reader.
    if (len(ids) > 14 or len(indices) > 22) and intent["links"]:
        ids = intent["focus"]
        indices = [i for i, e in enumerate(spec["edges"]) if e["source"] in ids and e["target"] in ids]
    view = exact_view(spec, intent, "mechanism", ids, indices)
    view["design_contract"]["grammar"] = "exact-flow"
    view["projection"]["abstraction_policy"] = "bounded-leaf-flow"
    if (intent["handback"] and len(ids) == len(spec["nodes"]) and len(ids) <= 10
            and not spec["groups"] and not any(e["source"] == e["target"] for e in spec["edges"])):
        view["semantic_grammar"] = "directed-process"
        view["abstract"] = False
    return view


def contract(spec, figure):
    """Full source-aware review context, separate from the image prompt."""
    return "\n".join([
        "Judge the actual image by matching positions, order, boundaries, repeated identity and the stated changes.",
        "Only listed panel occurrences can repeat a source object. A graphical alignment can express a relation without a wire.",
        json.dumps({"intent": figure["reader_intent"], "nodes": figure["macro_nodes"],
                    "relationships": figure["macro_edges"], "verbatim": figure["required_verbatim_labels"],
                    "source_annotations": spec["annotations"], "source_checks": spec["checks"]}, ensure_ascii=False)])
