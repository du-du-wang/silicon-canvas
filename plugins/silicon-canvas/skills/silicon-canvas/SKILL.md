---
name: silicon-canvas
description: Create and refine chip architecture, microarchitecture, algorithm/dataflow and semiconductor product images with Silicon Canvas and Image Gen. Use when the user wants a technical figure or product illustration, or explicitly requests Silicon Canvas.
---

Use the bundled Silicon Canvas MCP to turn the user's design into a source-backed Image Gen brief, then generate the actual image with the host's image tool.

Call `silicon_prepare` with the user's description. Infer useful defaults; do not require the user to choose a diagram category, supply node lists or fill out a specification. Preserve explicit visual choices. New figures use English labels by default, including when the description is Chinese.

Use the host model to create the requested specification and its `story` in the same response. Start with the question a reader should be able to answer from the image. Pair each decisive fact with a visible cue. Record explicit composition choices, including the orientation of comparisons. Use source IDs and edge indices to protect the relationships that must remain traceable. Distinguish reasonable assumptions from known facts. Call `silicon_compile` with the `preparation_id`. No separate semantic-model API key is needed.

Generate with the returned prompt and actual input roles:

- An engineering view with `guide_role: target_structure` uses its corresponding guide. If that required guide is unavailable, adjust the view before claiming controlled structure.
- A null `guide_role` means prompt alone. Algorithms use the mathematical dependencies and shapes. For aligned strips, continuous regions and successive views, keep positions and correspondence intact.
- A product or system illustration with an optional `composition_reference` can use the prompt alone. Logical regions and conceptual placement do not assert a measured die floorplan.

Use Image Gen when available. If the host has no image tool, deliver the compiled prompt and explain that image generation requires one. Do not substitute a hand-written SVG, draw.io diagram or another renderer for a requested Image Gen result. Do not rewrite the tool's art direction around a single example.

Use the returned `prompt` as-is and the `canvas` aspect (or its `gpt_image_size`) when the image tool lets you choose a size. The full rule set is at `contract_uri`; it is for review, not for generation.

## Review loop (always run it)

Image models rarely get a technical figure right in one pass. After every generated image:

1. Save the image to a file and call `silicon_review_image(artifact_id, image_path)`. It measures canvas use, margins, aspect, palette and near-duplicates, and returns a blind cold-read task.
2. Do the cold read. Best: give only the image and `cold_read.instructions` to a fresh context (a subagent or a separate model call) that has not seen the request or prompt. Otherwise write the cold read from the image alone before looking at the request again. Transcribe what is visible, including mistakes; do not correct it toward the intended figure. Score the `aesthetic_rubric` from the image.
3. After the independent reading, compare the actual image to the original brief and each `source_checks` item. Send `silicon_submit_review(artifact_id, attempt, cold_read, aesthetic, evidence=...)`. Map each check ID to an object with `status` (pass, fail, unclear), `evidence` (a concrete visual observation), and an optional `fix`. Report missing or misplaced details even when the labels are right. Use `host_findings` for remaining issues, setting `technical` to false for purely cosmetic suggestions.
4. Follow `decision.action`:
   - `inspect`: look at `pending_checks` on the same image and resubmit the complete evidence on the same attempt. Keep the original independent observation. Do not generate a new image.
   - `edit`: run Image Gen in edit mode on that attempt's image with `decision.prompt`.
   - `regenerate`: generate a new image from `decision.prompt` (with the guide listed in `image_inputs`).
   - `accept` or `stop`: show the image at `best_attempt.image_path`, which may be an earlier attempt. Explain remaining material differences. Treat `document_viewport` as optional placement advice for documents. Keep the original image intact.
   Then return to step 1 with the new image. Do not show intermediate attempts unless the user asks.

Compare `reading_check.cold_summary` with the intended point of the figure; a summary that misses the point is a hierarchy problem worth a host finding. A valid specification or layout preflight does not approve the bitmap. For user revisions, go through prepare/compile with `previous_artifact_id` and `feedback`; preserve the current source when the user only wants an appearance change.

Show the resulting image and briefly identify any material limitation. Export the drawing bundle with `silicon_export` when the user needs the prompt, source or handoff files. Keep the workflow within the user's requested scope.
