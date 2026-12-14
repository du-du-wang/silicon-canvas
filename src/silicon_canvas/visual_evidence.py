"""Visible facts shared by the art director and the *source-aware* reviewer.

Only mechanical observations go to the blind reader. The host gets a different
checklist for things that text and edge matching alone cannot establish.
"""
from __future__ import annotations

import re
from typing import Any


def unique(seq):
    return list(dict.fromkeys(s.strip() for s in seq if isinstance(s, str) and s.strip()))


def _product(content, fig, spec):
    brief = fig["render_brief"]
    visible = brief["visible_content"]
    treatment = brief["explanation_plan"]["mode"]
    subject = brief["subject"]
    art = brief["art_direction"]
    names = {n["id"]: n["label"] for n in spec["nodes"]}
    parts = subject["plan"]["source_physical_part_ids"]
    if treatment == "hero" and subject["plan"]["scale"] in {"rack", "server", "system"}:
        parts = list(names)
    inventory = []
    for region in visible["regions"] + visible["context_objects"] + visible["interface_symbols"]:
        if region.get("label"):
            inventory.append({"label": region["label"], "role": region.get("role", "part"),
                              "members": unique(region.get("members", []))})
    links = []
    for item in visible["relationships"]:
        pairs = [[names.get(a, a), names.get(b, b)] for a, b in item.get("source_node_pairs", [])]
        links.append({"source": item["source_label"], "target": item["target_label"],
                      "labels": unique(item.get("labels", [])), "endpoints": pairs,
                      "directionality": item.get("directionality", "")})
    product = {"mode": treatment, "subject": visible["primary_subject"],
               "parts": [names[i] for i in parts if i in names],
               "inventory": inventory, "links": links, "geometry": brief["composition_plan"]["geometry"],
               "projection": art["projection"], "text_free": visible["no_optional_text"],
               "directed_traffic": visible["relationship_portrayal"]["directed_traffic"]}
    content["product"] = product
    content["required"] = unique([*content["required"], *visible["required_verbatim_labels"]])
    # Hardware can be recognizable by appearance, with no label at all. Do not
    # require incidental copy, or reject the labels explicitly authorized here.
    if not product["text_free"]:
        copy = [subject["title"], *visible.get("optional_capability_labels", []), *product["parts"]]
        for obj in inventory:
            copy.extend([obj["label"], *obj["members"]])
        for link in links:
            copy.extend(link["labels"])
            for pair in link["endpoints"]:
                copy.extend(pair)
        if treatment == "assembly":
            copy.extend(g["label"] for g in subject["plan"]["source_ownership"])
        content["optional"] = unique(copy)


def enrich(content: dict[str, Any], fig: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    """Package the displayed view, excluding the unrelated detail in other views."""
    plan = fig.get("reader_intent") or {}
    family = content["family"]
    labels = {n["id"]: n["label"] for n in spec["nodes"]}
    content["required"] = unique(fig.get("required_verbatim_labels", spec.get("verbatim_labels", [])))
    content["optional"] = []
    if family == "render":
        _product(content, fig, spec)
    if family.startswith("visual:"):
        content["tracks"] = [{"label": labels[t["node"]], "values": t["values"], "outside": t["outside"]}
                             for t in plan.get("tracks", [])]
        by_edge = {index: c for edge, c in zip(fig["macro_edges"], content["connections"]) for index in edge["members"]}
        content["panels"] = [{"label": p["label"], "show": p["show"],
                             "nodes": [labels[key] for key in p["nodes"]],
                             "connections": [by_edge[i] for i in p["links"]]} for p in plan.get("panels", [])]
    if family == "behavior:state-machine":
        behavior = fig["behavior_plan"]
        content["initial"] = [labels[key] for key in behavior.get("initial_node_ids", [])]
        content["resets"] = unique(behavior.get("reset_notes", []))
        outputs = behavior.get("state_outputs", {})
        for node in content["elements"]:
            node["lines"] = unique(outputs.get(node["id"], []))
        content["optional"].extend(content["resets"])
    if family in ("diagram", "behavior:directed-process", "behavior:logical-topology") or family.startswith("visual:"):
        visible = {element["id"] for element in content["elements"]}
        for macro in fig.get("macro_nodes", []):
            visible.update(child.get("id") for child in macro.get("children", []))
        content["details"] = {n["label"]: n["detail"].strip() for n in spec["nodes"]
                              if n["id"] in visible and n.get("detail", "").strip() not in ("", n["label"])}
        if not family.startswith("visual:"):
            for node in content["elements"]:
                detail = content["details"].get(node["label"], "")
                if detail and len(detail) <= 64 and (plan.get("handback") or node["id"] in plan.get("focus", [])):
                    if re.search(r"[0-9<>=±×]", detail) and not node.get("children"):
                        node["lines"] = unique([*node["lines"], detail])
        content["optional"].extend(content["details"].values())
    if not fig.get("technical_annex") and family != "render":
        content["optional"].extend(spec.get("annotations", []))
    return content


def source_checks(content: dict[str, Any], fig: dict[str, Any], spec: dict[str, Any]):
    """Explicit inspections limited to the visible claim and non-textual facts."""
    plan = fig.get("reader_intent", {})
    checks = []

    def add(key, fact, look=""):
        checks.append({"id": key, "fact": fact, "look_for": look})

    if plan.get("question") and plan.get("proof"):
        add("reading", plan["question"], "Compare the blind reader's takeaway with the intended claim: " +
            plan["answer"] + " Cite what they inferred without the brief. If they missed the point, explain why.")
    for i, item in enumerate(plan.get("proof", []), 1):
        add(f"fact-{i}", item["fact"], item["show"] or "Cite concrete positions, shapes or labels.")
    product = content.get("product")
    if product:
        names = [item["label"] + (" (" + ", ".join(item["members"]) + ")" if item["members"] else "")
                 for item in product["inventory"]]
        add("subject", product["subject"], "Describe visible objects, scale, material, finish and projection. " +
            "Check against the requested " + product["mode"] + " treatment and " + product["projection"] + " projection.")
        if names or product["parts"]:
            add("membership", "Account for the requested parts without duplication or invented physical divisions.",
                "Inspect relative position, count and ownership. Intact enclosures can conceal internals. " +
                " / ".join(unique([*names, *product["parts"]])))
        if product["links"]:
            add("attachment", "Trace physical or logical attachments to the correct parts. Check each selected link.",
                " | ".join(f"{link['source']} → {link['target']} " + ", ".join(
                    a + " → " + b for a, b in link["endpoints"]) for link in product["links"]))
    if content.get("panels"):
        add("registration", "Repeated objects correspond across views and only the described differences change.",
            "Identify the fixed reference and what changed in each panel.")
    if content.get("tracks"):
        add("registration", "All tracks use one cell pitch with matching positions on the same axis.",
            "Compare alignment, occupied slots and extent. A blank position is different from zero.")
    if fig.get("behavior_plan", {}).get("tiers"):
        add("registration", "Repeated parts have corresponding ports on the correct shared resources.",
            "Check the repeated silhouettes at document scale, count the physical units, then trace each individual link.")
    if content["family"] == "algorithm" and plan.get("proof"):
        attached = [e["label"] + " — " + ", ".join(e["lines"]) for e in content["elements"] if e["lines"]]
        if attached:
            add("notation", "Quantities and axes match the objects that own them.",
                "Check placement and shape, including transposes or reductions where relevant. " + " / ".join(attached))
    if content.get("resets") or content.get("initial"):
        add("entry", "Initial " + ", ".join(content["initial"]) + ". " + " ".join(content["resets"]),
            "Where does the entry marker or reset land? Check reset priority and outputs where specified.")
    if plan.get("handback") and not checks:
        add("causality", plan["answer"], "Follow the outgoing payload and the event that authorizes or blocks progress.")
    user = fig.get("visual_contract", {}).get("user_intent", {})
    # A lossy paraphrase can turn 'side by side' into 'in parallel'. Use the
    # original request for comparison only, never as input to the blind reader.
    request = unique([user.get("description"), user.get("notes"), user.get("feedback")])
    if plan.get("direction") or (request and plan.get("proof") and not fig.get("technical_annex")):
        check = "Name the visible treatment, relative placement and reading direction."
        if request and not fig.get("technical_annex"):
            check += (" Verify explicit requirements against the original brief, including omissions from the plan. "
                      "Latest revision wins. " + "\n".join(request))
        add("direction", plan.get("direction") or "Honor the user's visual constraints.", check)
    if user.get("description") and not plan.get("proof") and not fig.get("technical_annex"):
        add("purpose", plan.get("answer") or spec["summary"] or spec["title"],
            "Compare the actual visual emphasis with the request. " + user["description"][:900])
    return checks


def review_checks(checks, content, comparison):
    """Distinguish real occlusion from a failed claim on a physical product.

    A reader should describe every uncertainty, even one outside the brief.
    Do not guess whether it matters. Ask for a specific observation that can
    stay attached to this attempt. Ambiguous diagrams always need repair.
    """
    required = list(checks)
    if content.get("product"):
        for i, detail in enumerate(comparison["unclear"], 1):
            required.append({"id": f"visibility-{i}", "fact": detail,
                             "look_for": "Does this uncertainty obscure a requested feature, count, attachment or label? "
                                         "Fail if so. Pass only for incidental physical detail outside the brief, "
                                         "with an explanation of what is and is not visible."})
    return required


def inspect(checks, evidence):
    """Ask for missing observations on the same bitmap; never infer them from words."""
    evidence = evidence or {}
    pending, differences = [], []
    for item in checks:
        observation = evidence.get(item["id"])
        if not isinstance(observation, dict):
            pending.append(item)
            continue
        status = observation.get("status")
        note = observation.get("evidence")
        if status not in {"pass", "fail", "unclear"} or not isinstance(note, str) or note.strip().lower() in {
                "", "pass", "ok", "yes", "no", "fail", "true", "false", "通过", "符合", "正确", item["fact"].lower()}:
            pending.append(item)
            continue
        if status != "pass":
            fix = observation.get("fix")
            if not isinstance(fix, str) or not fix.strip():
                fix = "Make this unambiguous: " + item["fact"] + " " + item["look_for"] + " Observed problem: " + note
            differences.append({"type": "source_" + status, "severity": "major", "where": item["id"],
                                "expected": item["fact"], "seen": note, "fix": fix.strip()})
    return pending, differences
