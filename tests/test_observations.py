"""Negative controls for the observations made after Image Gen, without network calls."""
from copy import deepcopy
import unittest

from silicon_canvas import feedback_loop as loop, generation_prompt as prompts, observations, visual_evidence
from tests.test_feedback_loop import GOOD_LOOKS, figure_png


def artwork(**values):
    return dict({"elements": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                 "groups": [], "connections": [], "family": "diagram"}, **values)


def link(text, **fields):
    return dict({"source": "A", "source_id": "a", "target": "B", "target_id": "b",
                 "label": text, "style": "solid"}, **fields)


def discrepancies(plan, **seen):
    read = dict({"texts": ["A", "B"], "connections": []}, **seen)
    checked = loop.compare(plan, prompts.allowed_text(plan, {}), read)
    return [item["type"] for item in checked["issues"]]


class ObservationTests(unittest.TestCase):
    def test_typesetting_is_not_permission_to_change_math(self):
        normal = observations.normalize
        for x, y in [("Kᵀ", "K^{T}"), ("v₁", "v_1"), ("−1.2", "-1.2"), ("a ≤ b", "a<=b")]:
            self.assertEqual(normal(x), normal(y))
        for x, y in [("-2", "2"), ("1.5", "15"), ("X", "x"), ("Kᵀ", "K"), ("x₀", "x⁰"), ("a>=b", "a>b")]:
            self.assertNotEqual(normal(x), normal(y))

    def test_parallel_relations_are_consumed_once_in_any_order(self):
        expected = artwork(connections=[link("!empty"), link("ack", style="dashed")])
        one = {"from": "A", "to": "B", "label": "!empty"}
        two = {"from": "A", "to": "B", "label": "ack", "dashed": True}
        self.assertEqual(discrepancies(expected, connections=[two, one]), [])
        self.assertEqual(discrepancies(expected, connections=[{**one, "label": "empty"}, two]), ["wrong_connection_label"])
        self.assertEqual(discrepancies(expected, connections=[one, dict(two, dashed=False)]), ["wrong_stroke"])
        self.assertEqual(discrepancies(expected, connections=[one, two, two]), ["duplicate_connection"])
        self.assertEqual(discrepancies(expected, connections=[one, {**two, "from": "B", "to": "A"}]),
                         ["reversed_connection"])
        self.assertEqual(discrepancies(expected, connections=[one, dict(two, bidirectional=True)]), ["extra_arrowhead"])

    def test_duplicate_labels_need_an_owner_qualifier(self):
        plan = artwork(elements=[{"label": "A", "id": "a", "owner": "P"},
                                 {"label": "A", "id": "c", "owner": "Q"}, {"label": "B", "id": "b"}],
                       connections=[link("")])
        observed = {"from": "A", "to": "B"}
        self.assertIn("unresolved_connection", discrepancies(plan, connections=[observed]))
        self.assertFalse(discrepancies(plan, connections=[{**observed, "from": "P/A"}]))

    def test_boundaries_are_about_membership_not_word_counts(self):
        group = {"label": "Pair", "members": ["A", "B"]}
        plan = artwork(groups=[group])
        self.assertFalse(discrepancies(plan, groups=[group]))
        self.assertIn("duplicate_groups", discrepancies(plan, groups=[group, group]))
        self.assertEqual(discrepancies(plan, groups=[dict(group, members=["B", "B"])]), ["wrong_membership"])

    def test_timing_needs_the_right_signal_under_the_right_sample(self):
        plan = artwork(timing={"axis": ["t0", "t1"], "rows": [{"label": "ready", "values": ["0", "1"]}]})
        actual = {"columns": ["t1", "t0"], "rows": {"ready": ["1", "0"], "grant": ["1", "0"]}}
        self.assertEqual(discrepancies(plan, texts=[], timing=actual),
                         ["wrong_timing_axis", "wrong_timing_values", "extra_timing_row"])
        self.assertIn("timing_not_read", discrepancies(plan, texts=[]))
        self.assertIn("missing_timing_row", discrepancies(plan, texts=[], timing=dict(actual, rows={})))

    def test_blank_slots_outside_a_boundary_are_distinct_from_zero(self):
        tracks = [{"label": "A", "values": ["", "-2", "1.5"], "outside": [0]},
                  {"label": "B", "values": ["0", "-2", "1.5"], "outside": []}]
        plan = artwork(tracks=tracks)
        self.assertEqual(discrepancies(plan, tracks=tracks), [])
        self.assertEqual(discrepancies(plan, tracks=tracks[::-1]), ["wrong_track_order"])
        wrong = deepcopy(tracks)
        wrong[0].update(values=["0", "2", "15"], outside=[1])
        self.assertEqual(discrepancies(plan, tracks=wrong), ["wrong_slots", "wrong_extent"])

    def test_correct_shape_text_does_not_explain_wrong_grid(self):
        plan = artwork(family="algorithm", elements=[{"id": "input", "label": "Aᵀ", "lines": ["3 × 4"]}])
        labels = ["A^T", "3×4", "3"]
        self.assertEqual(discrepancies(plan, texts=labels,
                         matrices=[{"label": "A^T", "rows": 4, "columns": 3}]), ["wrong_matrix_geometry"])
        self.assertEqual(discrepancies(plan, texts=labels,
                         matrices=[{"label": "A^T", "rows": 3, "columns": 4}]), [])
        self.assertIn("missing_annotation", discrepancies(plan, texts=["A^T", "3", "4"]))
        self.assertIn("unexpected_text", discrepancies(plan, texts=labels + ["9"]))

    def test_snapshots_preserve_direction_and_order_within_each_view(self):
        views = [{"label": name, "nodes": ["A", "B"], "show": "Transfer one item.",
                  "connections": [link(name)]} for name in ["Read", "Write"]]
        plan = artwork(panels=views, connections=[link("Read"), link("Write")])
        panels = [{"label": p["label"], "nodes": ["A", "B"],
                   "connections": [{"from": "A", "to": "B", "label": p["label"]}]} for p in views]
        self.assertFalse(discrepancies(plan, panels=panels))
        self.assertEqual(discrepancies(plan, panels=panels[::-1]), ["wrong_panel_order"])
        self.assertEqual(discrepancies(plan, panels=panels, connections=[{"from": "A", "to": "B"}]), ["cross_panel_link"])
        panels[0]["connections"][0]["label"] = "Write"
        self.assertEqual(discrepancies(plan, panels=panels), ["wrong_connection_label"])

    def test_assembly_ambiguity_must_be_resolved_against_requested_features(self):
        product = artwork(product={"parts": ["lid"]}, elements=[])
        self.assertIn("empty_render_read", discrepancies(product, texts=[]))
        read = {"texts": [], "connections": [], "summary": "One package.", "unclear": ["Rear edge hidden"]}
        comparison = loop.compare(product, [], read)
        checks = visual_evidence.review_checks([], product, comparison)
        self.assertEqual(len(checks), 1)
        self.assertEqual(visual_evidence.inspect(checks, {"visibility-1": {"status": "pass", "evidence": "ok"}})[0], checks)
        answer = {"visibility-1": {"status": "unclear", "evidence": "Cannot see the requested port."}}
        self.assertEqual(visual_evidence.inspect(checks, answer)[1][0]["type"], "source_unclear")
        self.assertIn("ambiguous", discrepancies(artwork(), unclear=read["unclear"]))

    def test_visible_instructions_are_checked_even_when_a_summary_loses_position(self):
        user = {"description": "并排比较两个视图", "feedback": "用同一比例"}
        figure = {"reader_intent": {"direction": "Parallel views.", "proof": [{"fact": "Compare.", "show": "Compare."}]},
                  "visual_contract": {"user_intent": user}}
        checks = visual_evidence.source_checks(artwork(), figure, {})
        check = next(item for item in checks if item["id"] == "direction")
        self.assertIn(user["description"], check["look_for"])
        self.assertIn(user["feedback"], check["look_for"])
        task = loop.cold_read_task("visual:comparison")
        self.assertNotIn(user["description"], str(task))
        self.assertIn("arrangement", task["instructions"])

    def test_combines_extraneous_headings_into_one_local_edit(self):
        plan = artwork()
        comparison = loop.compare(plan, ["A", "B"], {"texts": ["A", "B", "Start", "Legend", "End", "Extras"],
                                                      "connections": []})
        decision = loop.decide(comparison, loop.aesthetic_check(GOOD_LOOKS), [], [], generation_prompt="render")
        self.assertEqual(decision["action"], "edit")
        self.assertEqual(len(decision["change_list"]), 1)
        self.assertIn('"Start"', decision["prompt"])
        self.assertIn('"Extras"', decision["prompt"])

    def test_document_bounds_are_advisory_and_exclude_product_photography(self):
        source = figure_png(fill=0.45)
        image, _ = loop.load_image(source)
        original = image.tobytes()
        bounds = loop.inspect_image(image)["metrics"]["document_viewport"]["bounds_px"]
        self.assertTrue(0 < bounds[0] < bounds[2] < image.width)
        self.assertNotIn("document_viewport", loop.inspect_image(image, flat_figure=False)["metrics"])
        self.assertEqual(original, image.tobytes())

    def test_one_cosmetic_request_keeps_the_technically_sound_fallback(self):
        result = loop.compare(artwork(), ["A", "B"], {"texts": ["A", "B"], "connections": []})
        look = loop.aesthetic_check(GOOD_LOOKS)
        notes = [{"issue": "Simplify the elbow.", "technical": False}]
        first = loop.decide(result, look, [], [], generation_prompt="one", host_findings=notes)
        self.assertEqual(first["action"], "edit")
        self.assertTrue(first["technically_correct"])
        clean = {"decision": first, "score": 97, "aesthetic": look}
        second = loop.decide(result, look, [], [clean], generation_prompt="one", host_findings=notes)
        self.assertEqual(second["action"], "accept")
        later = {"decision": second, "score": 94, "aesthetic": look}
        broken = dict(later, score=100, decision={"technically_correct": False, "action": "stop"})
        self.assertIs(loop.best_attempt([clean, later, broken, {"status": "pending"}]), clean)
        self.assertIs(loop.best_attempt([clean, dict(later, score=99)])["decision"], second)
