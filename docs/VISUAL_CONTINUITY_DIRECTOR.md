# Visual continuity director

Use the managed shot graph for recurring characters, hero props and environments.
A text bible remains useful for intent, but independent text-to-video renders
are not a reliable identity-preservation method.

## Data flow

```mermaid
flowchart TD
  A[Owner-approved concept image or generated take] --> B[Project bible: immutable visual anchors]
  B --> C[Shot plan: primary anchor and visible details]
  C --> D[Existing image-to-video adapter]
  D --> E[Conditioning verification and candidate take]
  B --> F[Continuity review: canonical and sampled candidate frames]
  E --> F
  F -->|Observed drift, budget remains| C
  F -->|Unknown or manual review| G[Owner accepts or rejects]
  F -->|Technical and configured local vision pass| H[Accepted draft]
  G -->|Accept| H
  G -->|Reject, budget remains| C
  H --> I[Compose, audio direction, finishing, final QA]
```

- The owner registers an entity in revisioned `Bible.visual_anchors`. Each
  anchor identifies a managed image or video take, entity kind, design
  description and optionally a video timestamp. For a generated take the
  bible update creates an immutable snapshot sharing its existing content blob,
  with `source_take` provenance, so subsequent revisions do not invalidate the
  anchor. **Use the returned bible's take ID**, not the original generated ID.
- Use the same canonical take for later shots, not each latest generated
  output. The director checks registered entity mappings at enqueue time.
  A changed canonical design requires an explicit owner bible revision.
- `video.animate` sends **one opening frame** (by default the full frame of the primary anchor)
  to the current qualified image-to-video engine (native or owner-registered
  ComfyUI workflow). Other named entities in that frame share the condition;
  different reference images are review-only. First-image verification is
  required. The recipe records source and frame hashes, entity bindings and
  verification evidence. The actual motion or identity is not inferred from this.
- `video.review` compares each canonical frame against three chronological
  samples. The report includes per-entity visibility requirements, file hashes,
  timestamps, evidence and candidate SHA. Manual mode always requires owner
  review. Local-vision mode uses the operator's installed local Ollama vision
  model (configured with `STUDIO_VISION_MODEL`); no pulls or cloud requests.
  Uncertain/unavailable review pauses the run rather than consuming seed budget.
  Observed drift produces entity-specific retry instructions. The attempt budget,
  selected upstream takes and canonical references remain unchanged.
- `require_audio` is independently verified by the review gate, even when the
  image-to-video role was selected. Missing or inaudible audio is a review
  defect, not proof that the selected image-to-video model produces audio.
- Direct animation jobs retain a needs_review receipt. A managed run schedules
  the continuity review automatically even for a one-attempt technical draft.
  Only an owner can approve a take manually or authorize autonomous draft
  acceptance. A model's sampled pass remains advisory, not final creative approval.

## Typed contracts

Owner bible update (example IDs are illustrative, use a real managed take):
```json
{
  "expected_revision": 1,
  "brief": "A clockmaker winds a clock.",
  "visual_anchors": {
    "clockmaker": {
      "kind": "character",
      "description": "Same face, spectacles, hair and clothing as approved frame.",
      "take": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
      "seconds": 1.5
    }
  }
}
```

Then a `video.animate` operation:

```json
{
  "capability": "video.animate",
  "slot": "shot-02",
  "role": "image-to-video",
  "prompt": "The clockmaker gently winds the clock.",
  "inputs": [{"take": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}],
  "frames": 81,
  "generation": {"quality": "production"},
  "visual_continuity": {
    "primary": "clockmaker",
    "review_mode": "manual",
    "require_audio": true,
    "references": [{
      "entity": "clockmaker",
      "kind": "character",
      "description": "Same face, spectacles, hair and clothing as approved frame.",
      "input_index": 0,
      "seconds": 1.5,
      "visible_details": "Same face shape, hair, glasses and outfit."
    }]
  }
}
```

Use explicit managed take IDs or earlier accepted step sources in a ProductionRun.
For review requests the candidate video is the first input, and input_index
counts only the following references (zero-based). All supplied reference inputs
must be mapped. Up to four entities per shot; multiple entities can point at the
same source. If a close-up deliberately hides a face, specify only features
that should be visible (e.g. gloves, sleeves and clock casing); don't assert facial
identity from that sample. When no video timestamp is supplied, use the middle
frame. An image must not have a timestamp.

## Real-device validation

Reuse the first approved clockmaker take from the completed production. The
restoration/finishing engine is irrelevant to this specific identity test.
First qualify the **already installed** role, then run the two new shots.
No new weights are needed if the installed/pinned model supports image-to-video.

```bash
python3.12 video.py benchmark --role image-to-video --model ltx25-mlx-q4 --bits 4 --pin --wait 3600

REF=output/validation/full-production-1798888527/shot-1.mp4
OUT="output/validation/visual-continuity-$(date +%s)"
python -m tests.backend.validate_production --reference "$REF" --bits 4 \
  --continuity-only --out "$OUT"
```

Inspect `shot-2.mp4` and `shot-2-continuity/` (reference and candidate sample
JPEGs and review.json). Approve or reject the current candidate, then the next:

```bash
python -m tests.backend.validate_production --out "$OUT" --accept shot-2
# Or: python -m tests.backend.validate_production --out "$OUT" --reject shot-2 --note "The clock casing changes."
```

Repeat for shot-3. The composed master includes the original approved source
clip. This test assumes the original 81-frame 24fps clockmaker validation shot.
For arbitrary films use the typed operation and plan, not this fixed test fixture.
Omit `--continuity-only` for the full audio/finishing/QA validation; pass
`--continuity-review local-vision` on first creation to use an installed reviewer.
A one-shot input-image pin is not a synchronized-audio qualification.

## Limits

This is a first-frame conditioning and sampled cross-shot review foundation,
not true multi-reference identity conditioning (e.g. learned character
embeddings/character LoRA or independently generated alternate-angle keyframes).
The current adapters cannot promise exact facial structure across large viewpoint
changes. Opening-frame geometry can also constrain each shot's initial composition.
The local model may be wrong or unable to compare multiple images precisely;
always inspect final edits. The legacy monolithic film/episode path is not
automatically upgraded by these options; use a managed ProductionRun for the
new strict continuity workflow. No face-recognition score or automatic
professional-quality certification is claimed.

## Distinct compositions, not repeated opening shots

The canonical anchor identifies the subject, not the intended shot size.
For same-viewpoint detail shots, set `visual_continuity.opening_crop` to normalized
`x, y, width, height` (all within the source image), and set `framing` to the
intended visible composition. The worker extracts the canonical frame, records
its SHA, creates a separate pixel-accurate crop **before inference**, and sends
that image to the existing image-to-video runtime. Review still compares the
uncropped canonical frame. The crop must contain at least 64 native pixels per
axis; it does not synthesize detail or a new viewing angle. Choose crop
coordinates for the actual approved composition, not a generic subject class.
Local-vision review also runs the existing composition/action gate; manual mode
still requires owner review. The validation fixture uses the known clockmaker
reference geometry and distinct detail/medium framing.

To exercise both the new compositions and the audio handoff without paying the
finishing cost, use a fresh run (the existing saved run cannot change plans):

```bash
REF=output/validation/full-production-1798888527/shot-1.mp4
OUT="output/validation/scene-continuity-$(date +%s)"
python -m tests.backend.validate_production --reference "$REF" --bits 4 \
  --scene-audio --replace-native --out "$OUT"
```

Review/accept shot-2, shot-3 and audio separately with `--out "$OUT" --accept STEP`.
The scene preview exports the approved audio-directed take as master; it omits
finishing. `--continuity-only` alone still tests visual assembly and **does not**
run the audio director. `--replace-native` is explicit permission to reconstruct
the complete no-dialogue scene soundtrack, using installed resources only.
If required sources fail, the audio step blocks with retained diagnostics; it
never silently replaces part of the mix or requires regeneration of accepted
picture takes. After resolving unavailable runtime or sound resources, resume
the existing blocked step within its attempt budget with
`python -m tests.backend.validate_production --out "$OUT" --retry-blocked`.
Set `--audio-resource-mode low` for recorded sources only on new runs.
For a genuinely different camera angle, supply an additional approved managed
**image** as an input and set `opening_input_index` to that image's zero-based
index among the reference inputs. It must not replace an entity's canonical
reference or be one of the identity-reference indices. The actual opening and
original canonical hashes are stored separately; review compares the canonical
design against the new shot. If provided, `opening_crop` applies to this image.
Use this option only when an alternate view already exists; Rushes does not
automatically synthesize new-angle keyframes or promise pose-independent
identity preservation. A crop is not multi-view generation.
