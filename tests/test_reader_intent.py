"""Independent fixtures for scope choice, geometry, artwork and handoff."""
import asyncio
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from mcp.client import Client

from silicon_canvas import bundle, engine, generation_prompt as prompts, lane_layout, layout_guide, reader_intent
from silicon_canvas.mcp_server import create_server
from tests.test_feedback_loop import GOOD_LOOKS, figure_png


def diagram(names, arcs=(), category="dataflow"):
    return {"title": "Processing", "summary": "Follow the selected change.", "category": category, "groups": [],
            "nodes": [{"id": name, "label": name.upper(), "group": "", "kind": "memory", "detail": ""}
                      for name in names],
            "edges": [{"source": a, "target": b, "label": text, "kind": kind} for a, b, text, kind in arcs]}


def story(**kwargs):
    return {"question": "Where does an item go?", "answer": "Only the named positions change.",
            "proof": [{"fact": "Observe the output.", "show": "Read from left to right."}], **kwargs}


def mapping():
    return {**diagram(["src", "dst"]), "story": story(tracks=[
        {"node": "src", "values": ["", "-2", "1.5"], "outside": [0]},
        {"node": "dst", "values": ["0", "-2", "1.5"]}])}


def compile_spec(spec, **settings):
    result = engine.compile_manual({"spec": copy.deepcopy(spec), "settings": {"representation": "diagram", **settings}})
    return result, next(f for f in result["figures"] if f["primary"])


def star(n):
    ids = ["leaf" + str(i) for i in range(n)]
    return {**diagram(ids + ["bus", "output"], [(x, "bus", "req", "data") for x in ids] +
                      [("bus", "output", "", "data")], "architecture"),
            "story": story(form="network", links=list(range(n + 1)))}


class IntentTests(unittest.TestCase):
    def test_original_chinese_belongs_to_evidence_not_the_default_labels(self):
        messages, _ = engine.prepare_request({"description": "展示缓存之间的关系"})
        user = json.loads(messages[1]["content"])
        self.assertEqual(user["image_label_language"], "en")
        self.assertIn("story", user["specification_schema"]["properties"])
        self.assertIn("mapping", user["visual_forms"])
        self.assertIn("translate the meaning", messages[0]["content"])

    def test_registered_mapping_is_a_primary_not_a_hardware_plate(self):
        spec = mapping()
        before = copy.deepcopy(spec)
        result, fig = compile_spec(spec)
        self.assertEqual(spec, before)
        self.assertEqual(fig["generation_family"], "visual:mapping")
        self.assertIn("Outside the solid boundary: slots 1", fig["generation_prompt"])
        self.assertIn('[blank] | "-2" | "1.5"', fig["generation_prompt"])
        self.assertFalse(fig["requires_layout_guide"])
        self.assertFalse(fig["generation_inputs"])
        self.assertFalse(layout_guide.render(result, fig))
        self.assertEqual(fig["reader_intent"]["focus"], ["src", "dst"])
        self.assertEqual(fig["source_checks"][0]["id"], "reading")
        self.assertEqual(fig["review_task"]["source_checks"], fig["source_checks"])
        with zipfile.ZipFile(io.BytesIO(bundle.build(result, fig["id"]))) as pack:
            folder = f'figures/{fig["id"]}/'
            self.assertEqual(json.loads(pack.read(folder + "reader-intent.json")), fig["reader_intent"])
            self.assertEqual(pack.read(folder + "prompt.txt").decode(), fig["generation_prompt"])
            self.assertNotIn(folder + "layout-guide.png", pack.namelist())
            self.assertNotEqual(pack.read(folder + "contract.txt"), pack.read(folder + "prompt.txt"))

    def test_story_references_cannot_mutate_source(self):
        for change in [dict(links=[True]), dict(links=[4]), dict(focus=["ghost"]), dict(form="ad"),
                       dict(tracks=[{"node": "src", "values": ["1"], "outside": [1]}]),
                       dict(tracks=[{"node": "src", "values": ["1"]}, {"node": "dst", "values": ["1", "2"]}]),
                       dict(tracks=[{"node": "src", "values": ["1"]}] * 2),
                       dict(tracks=[{"node": "src", "values": [1]}])]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                engine.normalize_spec({**diagram(["src", "dst"]), "story": story(**change)})

    def test_legacy_extent_inference_without_device_names(self):
        spec = {**diagram(["box", "out"], [("box", "out", "request", "data")]),
                "checks": ["A request straddles the boundary."], "layout": "Show an out-of-bounds slice."}
        result, fig = compile_spec(spec)
        self.assertEqual(fig["generation_family"], "visual:spatial")
        self.assertIn("straddles", fig["generation_prompt"])
        self.assertNotIn("story", result["spec"])
        spec["story"] = story(form="network", links=[0])
        self.assertFalse(compile_spec(spec)[1]["generation_family"].startswith("visual:"))

    def test_two_views_have_exact_local_edges_and_canonical_identity(self):
        spec = diagram(["source", "a", "b"], [("source", "a", "", "data"), ("source", "b", "", "data")])
        frames = [{"label": label, "show": "Select a different destination.", "nodes": ["source", "a", "b"],
                   "links": [i]} for i, label in enumerate(["First", "Second"])]
        spec["story"] = story(form="sequence", panels=frames, links=[0, 1])
        result, fig = compile_spec(spec)
        self.assertEqual(fig["generation_family"], "visual:sequence")
        self.assertEqual(len(result["spec"]["nodes"]), 3)
        content = prompts.figure_content(fig, result["spec"])
        self.assertEqual([p["connections"][0]["target"] for p in content["panels"]], ["A", "B"])
        self.assertIn("Second", prompts.allowed_text(content, result["spec"]))
        frames[1]["nodes"].remove("b")
        with self.assertRaisesRegex(ValueError, "endpoints"):
            engine.normalize_spec(spec)

    def test_dense_projection_keeps_the_only_requested_control_path(self):
        spec = engine.normalize_spec(diagram(["p" + str(i) for i in range(18)],
                    [("p1", "p0", "grant", "feedback"), ("p2", "p3", "extra", "data")]))
        spec["story"] = reader_intent.normalize(story(form="network", links=[0]), spec)
        plan = reader_intent.plan(spec, {}, "")
        main = reader_intent.protect_scope(spec, plan, None)
        self.assertEqual(main["node_ids"], ["p0", "p1"])
        self.assertEqual(main["edge_indices"], [0])
        self.assertEqual(main["projection"]["deferred_edges"][0]["index"], 1)
        self.assertEqual(len(spec["nodes"]), 18)

    def test_two_sided_handback_survives_projection_and_uses_feedback_stroke(self):
        spec = diagram(["b", "c", "a"], [("a", "b", "data", "data"), ("b", "c", "data", "data"),
            ("c", "b", "grant", "feedback"), ("b", "a", "ready", "feedback")], "microarchitecture")
        result, fig = compile_spec(spec)
        self.assertTrue(fig["reader_intent"]["handback"])
        self.assertEqual(sorted(fig["reader_intent"]["links"]), [2, 3])
        content = prompts.figure_content(fig, result["spec"])
        self.assertCountEqual(["solid", "solid", "dashed", "dashed"], [r["style"] for r in content["connections"]])
        self.assertEqual({len(r["points"]) for r in fig["behavior_plan"]["routes"]}, {2})

    def test_common_span_comes_from_edges_not_the_names_or_count(self):
        for n in (3, 4, 5):
            with self.subTest(n=n):
                result, fig = compile_spec(star(n))
                plan = fig["behavior_plan"]
                self.assertEqual(plan["port_alignment"], "shared-tiers")
                routes = plan["routes"]
                self.assertEqual(len(routes), n + 1)
                self.assertEqual(len({r["points"][1][0] for r in routes if r["target"] == "bus"}), n)
                for route in routes:
                    a, b = route["points"]
                    self.assertEqual(a[0], b[0])
                    self.assertLess(a[1], b[1])
                self.assertEqual(result["spec"]["edges"], engine.normalize_spec(star(n))["edges"])
                self.assertIn("continuous band", fig["generation_prompt"])
                self.assertTrue(layout_guide.render(result, fig))

    def test_illegal_tiers_fall_back_without_fictitious_junction(self):
        for a, b in [("leaf0", "output"), ("output", "bus"), ("leaf0", "bus")]:
            spec = star(4)
            spec["edges"].append({"source": a, "target": b, "kind": "control", "label": "grant"})
            self.assertIsNone(lane_layout.layered(engine.normalize_spec(spec)))

    def test_explicit_aspect_overrides_auto_layout(self):
        shape = {"requires_layout_guide": True}
        content = {"elements": []}
        explicit = {"aspect": "1:1"}
        self.assertEqual(prompts.choose_canvas(shape, explicit, content, (1700, 700))["aspect"], "1:1")
        auto = dict(explicit, automatic_visual_settings={"requested": {"aspect": "auto"}})
        self.assertEqual(prompts.choose_canvas(shape, auto, content, (1700, 700))["aspect"], "21:9")


class ReviewHandoffTests(unittest.TestCase):
    def test_inspection_does_not_spend_another_generation_or_leak_the_answer(self):
        async def run():
            with tempfile.TemporaryDirectory() as work:
                path = Path(work) / "test.png"
                path.write_bytes(figure_png())
                async with Client(create_server(Path(work) / "store")) as client:
                    async def call(name, **kw):
                        response = await client.call_tool("silicon_" + name, kw)
                        self.assertFalse(response.is_error, response.content[0].text[:200])
                        return response.structured_content
                    data = await call("compile", spec=mapping(), settings={"representation": "diagram"})
                    self.assertIsNone(data["guide_role"])
                    self.assertIsNone(data["guide_path"])
                    aid = data["artifact_id"]
                    start = await call("review_image", artifact_id=aid, image_path=str(path))
                    self.assertNotIn("SRC", json.dumps(start["cold_read"]))
                    self.assertNotIn("Where does an item", json.dumps(start["cold_read"]))
                    read = {"texts": ["SRC", "DST", "-2", "1.5", "0"], "summary": "Left position fills with zero.",
                            "connections": [], "tracks": [{"label": "SRC", "values": ["", "-2", "1.5"], "outside": [0]},
                                                            {"label": "DST", "values": ["0", "-2", "1.5"]}]}
                    req = dict(artifact_id=aid, attempt=1, cold_read=read, aesthetic=GOOD_LOOKS)
                    pending = await call("submit_review", **req, evidence={"reading": {"status": "pass", "evidence": "ok"}})
                    self.assertEqual(pending["decision"]["action"], "inspect")
                    self.assertEqual(start["source_checks"], pending["pending_checks"])
                    evidence = {check["id"]: {"status": "pass", "evidence": "The first slot changes from blank to zero."}
                                for check in start["source_checks"]}
                    evidence["reading"] = {"status": "fail", "evidence": "Reader cannot tell that the position changed.",
                                           "fix": "Distinguish the changed slot."}
                    final = await call("submit_review", **req, evidence=evidence)
                    self.assertEqual(final["decision"]["action"], "edit")
                    self.assertEqual(final["decision"]["change_list"], ["Distinguish the changed slot."])
                    self.assertFalse(final["best_attempt"]["technically_correct"])
                    record = json.loads((await client.read_resource(data["review_uri"])).contents[0].text)
                    self.assertEqual(len(record["history"]), 1)
                    self.assertEqual(record["history"][0]["source_evidence"], evidence)
        asyncio.run(run())
