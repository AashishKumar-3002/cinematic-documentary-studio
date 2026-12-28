# ITOKIRI | Why the pilot feels like an animatic

**Decision for the producer** — Keep the visual development. Reject this render as proof of finished character animation. Before another episode, require one short performance test that succeeds at normal speed without sound. The principal failure was my choice of production method and my failure to enforce the studio’s existing review steps.

## 1. What the comparison actually establishes

The [official production guide](https://higgsfield.ai/guides/itokiri-anime) describes a 45-second learning exercise, a first pilot made from four takes over three scenes, and a larger completed production of about four and a half minutes, 23 scenes and 268 generations. These are different benchmarks. The guide does not establish that 268 video jobs were required, that every result was used or what it would cost us. The [published project](https://higgsfield.ai/@higgsfield.studio/projects/itokiri) establishes the story and visual premise.

I reviewed the public text, the current connected Anime Studio instructions, our production files, the local export metadata and the earlier frame review. I did not obtain an independently playable copy of the published master for a synchronized motion or audio comparison. The frame counts below describe our file alone. The qualitative comparison uses the filmmakers’ account. I did not run new generations or make project changes for this audit.

## 2. Follow the data into the renderer

[Watch the local export](ITOKIRI.mp4) · [Inspect the sampled frames](review.jpg) · [Inspect the renderer](render.py)

| What we recorded | What actually drove the output |
|---|---|
| 45 seconds, 21:9, 24 fps | Verified 1,080 decoded picture frames at 1512 × 648 and 45 seconds of mono audio. These are delivery properties. |
| A detailed scene prompt and numbered sheets | The local render reads four illustration grids and six single PNGs. Selected references informed illustration generation. The sheets never conditioned a video take. |
| Character animation | The grids supply 16 drawings. Together with the six stills, 22 distinct source images fill 28 picture segments, followed by 13 black frames. A source can recur at another crop. |
| Movement | A changing affine camera crop, snow particles, steam, ink dots, a strike streak and a blade highlight change the pixels. The underlying actors remain fixed within each drawing. |
| Sound performances | The renderer synthesizes tones and filtered noise. No spoken Japanese, recorded actor performance or production recording is present. |
| A production plan | [production.json](../production.json) contains no canonical design entries, zero frames and an empty shot list. A separate Python list owns the entire timeline. |

**The decisive test** — Disable the camera transforms and atmospheric effects mentally. Does Yui still transfer the weight of the cup through her wrists? Does Aki pivot through her hips? Does Father raise his hand? There are different poses, but no continuous performance for those actions. Exporting at a higher frame rate or resolution would preserve that limitation.

## 3. Where the local path diverged

| Stage | Failure and consequence | Corrective action |
|---|---|---|
| Route selection | The local anime recipe set direction. I did not run a Higgsfield footage job. I silently accepted a lower production tier when no paid budget was authorized. | Distinguish planning, animatic, generated motion and finished film in the output record. Show a quote and a free alternative when the selected route cannot deliver the requested performance. |
| Brief | The [original brief](../brief.md) specifies a black cloak and low knot. The later [yard prompt](../sheets/distance.md) uses a red coat, hat, different hair and a post-fight injury. | Promote approved design traits across scenes. Keep injury, fatigue and prop damage tied to events. Record which version wins. |
| Scene intent | My defensive paper projectile supplies an action beat that the original script lacked, but the audience has little evidence of where it came from or why the parents matter. | Give the attack a visible cause. For example, a sharp fold forms in an empty sleeve reflected in the tea. Let that same fold cross the frame. Preserve the source of the threat as the final reveal. |
| Input map | Earlier scene sheets still show the previous costume. The corrected yard sheet belongs to another moment. The final render mixes independent still sources. | Rebuild only affected sheets from one approved character version. Assign every active panel to a shot. Exclude unused designs from conditioning where supported. |
| Motion | Four-panel still requests encouraged independent compositions. No video take, rig performance or drawn in-between pass connected them. | Produce real time-based takes or draw the connecting action. Keep the camera locked for the initial test so a zoom cannot conceal missing acting. |
| Editorial handoff | I bypassed the six-frame technique by building a clean timeline. There was no generated lead-in to inspect or trim. | For a sheet-conditioned take request six frames, inspect the actual cut, then remove all sheet or blended frames. Never add a sheet after generation to simulate conditioning. |
| Selection | The four grids represent different parts of the film. They are not competing interpretations of the same performance. | Generate or draw alternatives only for failed beats. Keep the selected version, rejected reason, source range, cost and continuity notes. |
| Review | [check.py](check.py) reads every frame but retains only 32 for visual review. Its assertion checks frame count. It never evaluates acting or sound. | Review at speed, then silent, then audio alone. Inspect adjacent frames at contact, eye changes and every cut. Record observed defects separately from tests passed. |

The guide’s own trial-and-revision process matters here. [Steps 4–7](https://higgsfield.ai/guides/itokiri-anime) describe checking real lead lengths, correcting identity with closer face reference, carrying injuries between scenes, trying longer takes and replacing selected material. Those are ways to improve actual footage. None can supply missing footage.

## 4. Timecoded review of our cut

Frame numbers are zero-based at 24 fps. Labels below are observations or editorial judgments about the local pilot.

| Time | Finding | Fix and acceptance test |
|---|---|---|
| 0–5.33 | Environment, planted boot and rear pose communicate arrival. Repeated crunches imply more movement than is visible. | Show one complete weight transfer. Contact, compressed snow and sound must agree. |
| 5.33–9.50 | The two views of the villager use one illustration. Camera travel traces a connection but there is no snag, recoil or waking breath performance. | Draw tension, cheek fold, release and settling. Keep one strand continuous. |
| 11.75–16 | The tray and guard inserts explain the knock motif, largely through audio. | Animate a fingertip lifting, contacting and releasing per tap. Establish the same timing in the ending. |
| 16–25.71 | The offer reads clearly at frame 526. A close-up reinforces it. The pickup and extension jump between poses. The kettle and cup positions need a continuity pass. | Keep a single cup in contact with both hands. Show the rim turning away, the elbow extension and tea settling. Keep the positions of the second cup and kettle fixed. |
| 25.71–29.42 | The sister looks aside and ducks. She disappears in the strike setup. The attacker arrives without an established line of travel. | Keep the ochre sleeve low in frame. Show the threat crossing a familiar background landmark before contact. |
| 29.42–32.63 | Contact reads through the cut to steel and paper fragments. Frame 706 begins a three-frame drawing. Frames 709–745 reuse one extended pose, including a closer crop. | Plant the foot, initiate from hips, add a purposeful smear and draw at least one different recovery silhouette. Track grip, elbow, blade tip and coat lag. |
| 32.63–37 | Facial identity is strongest where the approved drawings are reused directly. This does not show the eyes actually tracking the blade. | Draw the pupil shift first, then a slight chin drop and exhale. Keep the hat shadow anchored. |
| 37–44.46 | Frames 888–1066 use one reflection drawing for 179 frames, about 7.46 seconds. The hand is up at the reveal. The sound arrives much later. This gives away the answer before the question. | Separate the reflected background, parents and hand. Start with hand down. After the two taps, raise it and make one contact synchronized to the knock. Keep the last 13 frames black. |

**Verdict** — The order reads. The causality and emotional payoff are weaker. Replacing only the final knock with performed motion would improve the ending more than extra snow or a sharper export.

## 5. Character drift and scope mistakes

- **Eyes.** Compare [breath](../references/distance/breath.png) and [resolve](../references/distance/resolve.png) with the raised profile around frame 656. The eyelid opens farther in the profile. Some widening can express surprise. Correct the lid contour and pupil scale before changing the acting.
- **Hat.** The straw hat survives, but the crown and brim relationship changes when she looks up. Establish front, profile and low-angle construction with the ellipse tied to head tilt. Compare at like angles before calling an intentional perspective change a defect.
- **Coat and hair.** Compare [the model](../references/distance/coat.png) with [tea](offer.png) and [combat](strike.png). The red cools toward plum and hair length varies. Use one red base, one moonlit shadow and a fixed shoulder landmark. Match the same light before grading.
- **Wound.** My earlier report treated missing thigh slits as definite drift. The supplied yard excerpt explicitly happens after a fight. There is no established injury onset in the tea pilot. Keep an intact pre-injury version unless the story places the wound earlier.
- **Speech.** I incorrectly generalized the wordless yard instruction to the entire pilot. The original direction allows Yui to speak Japanese while Aki remains silent. Restore the two short lines with distinct emotional readings if following that brief. Keep the later yard silent. Verify Japanese text encoding before recording.

## 6. What the setup can and cannot do

The current Higgsfield connector responds to read requests. Its Anime Studio video instructions currently identify kling_4_5_preview as a default route with a separate native route under certain conditions. That describes today’s connector guidance, not proof of the historical production model, account entitlement, output quality or price. A previous account search returned no matching ITOKIRI project. The local pilot’s inputs and rendering code are stronger evidence of what actually ran.

The repository’s [directed workflow](../../../workflows/directed.md) already calls for a difficult motion proof, contact review and iteration. I skipped those steps. The [anime workflow](../../../workflows/anime-fiction.md) documents rigged alternatives. No such rig drives this pilot. The project still says brief while the cut awaits review. The gap is the lack of an enforced handoff from planned shot to approved moving take to edit.

The RTX 3050 laptop’s 4 GB VRAM did not cause the held poses. This renderer never asked a motion model to animate them. A larger GPU would leave this code’s result essentially unchanged. Local rigging, key animation, compositing, sound and encoding remain viable. No evidence here establishes that a particular local video model can match the reference on this machine. A hardware purchase is premature.

## 7. Smallest useful next experiment

**Keep Episode 2 paused.** Reuse the pilot’s designs and test six seconds of original action. No further production has been authorized by this report.

1. **0–2 seconds.** Yui extends the cup. Aki reaches. Both wrists, cup and tea surface move together. No camera movement.
2. **2–3 seconds.** A paper fold snaps outward. Yui pulls down. The audience can point to the danger before the sword moves.
3. **3–4 seconds.** Aki plants, cuts and recovers. One blade, intact hand silhouette, paper recoil and a visible consequence.
4. **4–6 seconds.** The wrist turns. A reflection appears only on the steel. The eye line lands on it. No premature raised hand.

| Route | What to test | Stop condition |
|---|---|---|
| Local, no provider spend | Draw key poses and breakdowns with a fixed background, separate cup, hands, blade, sleeves and reflected figures. Use a rig only where it preserves shapes. | Reject if posing still jumps or the sequence needs sound to explain contact. |
| Connected video provider, after approval | Verify supported inputs and duration, quote one short test and a capped retry separately, then use the approved sheet as actual input. Save job ID and original footage. | Reject if identity breaks, the cup changes hands incorrectly, the sheet bleeds through or action cannot be read. Do not batch the remaining film. |
| Hybrid | Use the best passing performance and composite the precise thread and reflection locally. | Reject if local fixes hide missing acting or introduce sliding contact. |

At 24 fps this test has 144 clean frames. Acting on twos allows 72 exposure slots, not a quota of 72 unique full backgrounds. Use holds for thought and individual drawings for fast contact. First watch without sound and ask what caused the cut. Then inspect full-size frames around contact, recovery and reveal. Only expand after the same version passes story, identity, motion and audio review.

## 8. Recommended repository changes, in order

1. Separate the requested output level from the engine selected. If the requested moving take is unavailable, label the fallback and present the tradeoff before a full render.
2. Make one shot record own design version, scene-specific state, active reference files, action, duration, approved take, source in/out and audio cues. Derive sheets and edit lists from it.
3. Require a linked motion proof for character-led animation. A successful encode alone cannot satisfy the review.
4. Add orphaned-reference, stale-sheet, missing-take and duration checks. Track provider jobs and local drawing sequences equally. Add a contact-frame strip and side-by-side identity review.
5. Keep human judgments explicit. A script can detect an empty shot list. It cannot certify that a glance feels frightened or that a surprise works.

**Recommendation** — Fix the performance handoff before adding more skills, widening the asset library or buying hardware. The most useful deliverable from the next attempt is one convincing interaction with a reproducible production record.
