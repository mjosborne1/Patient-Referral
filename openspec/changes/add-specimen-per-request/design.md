# Design: Specimen per Request

## Decisions (grill-me, 2026-12-10)

| # | Question | Decision |
|---|----------|----------|
| 1 | Number of specimens and linkage | Several specimens. Each test is tagged to exactly one. |
| 2 | Default tag | Suggested from the test, then confirmed by the user. |
| 3 | Confirmation | Suggested tags are marked with their reason. ✓, a dropdown change or Accept all confirms them. Submit is blocked until all are confirmed. |
| 4 | Choosing a tube | Presets for the common containers (type, container and additive), with editable details, plus Other. |
| 5 | Layout | A Specimens list of one-line cards, then a tests table with a Specimen column. A new tube copies the previous collection details. |
| 6 | Not-yet-collected specimens | Not modelled. Every specimen is collected (`available`). A test collected later is tubeless. |
| 7 | Tube missing for a test | The test suggests "no specimen (collection centre)" and offers **+ Add <tube>**. Tubeless is a normal, confirmable choice. |
| 8 | Delivery | OpenSpec, TDD, implementation, a browser check, then push to `main`. |

## Presets (codes checked on Ontoserver, 2026-12-10)

| Key | Label | Specimen.type (specimen-type-1) | Container.type (SNOMED) | Additive (v2-0371) |
|---|---|---|---|---|
| edta | EDTA (lavender) | 258580003 Whole blood specimen | 706052002 Evacuated blood collection tube | EDTK Potassium/K EDTA |
| sst | SST (gold) | 119364003 Serum specimen | 1344963002 Evacuated blood collection tube with clot activator and gel separator | SST Serum Separator Tube (Polymer Gel) |
| lihep | Lithium heparin (green) | 119361006 Plasma specimen | 767390000 Evacuated blood collection tube with heparin lithium and gel separator | HEPL Lithium/Li Heparin |
| citrate | Sodium citrate (light blue) | 119361006 Plasma specimen | 706052002 Evacuated blood collection tube | C32 3.2% Citrate |
| fluoride | Fluoride oxalate (grey) | 119361006 Plasma specimen | 767660003 Evacuated blood collection tube with sodium fluoride | NAF Sodium Fluoride |
| urine | Urine container | 122575003 Urine specimen | 706054001 Urine specimen container | n/a |
| swab | Swab | 257261003 Swab | 1164281000168108 Swab specimen container | n/a |
| other | Other… | chosen with the existing specimen-type search | n/a | n/a |

The specimen type stays within the AU value set. The more specific SNOMED types, such as *Blood
specimen with EDTA*, are not in `specimen-type-1`, so the tube is carried by the container and the
additive.

## Suggestion (`specimen.py`, `POST /api/specimens/suggest`)

1. **Usual tube.** A curated map from SNOMED test code to preset, covering the tests in the order
   sets and other common AU tests (FBC → EDTA; U&E, LFT, TSH, lipids → SST; coagulation and INR
   → citrate; fasting glucose → fluoride; urine MCS → urine).
2. **SNOMED.**
   - Ontoserver ECL `>> (<code> . 116686009)` gives the test's specimen and its ancestors.
   - A preset matches when its `Specimen.type` is in that set, and is the only preset that does.
     Generic blood is ignored, and plasma, shared by three presets, is ambiguous.
   - Results are cached per code. A failure skips this layer.
3. **Name hint.** Regular expressions on the display text: serum → SST, urine → urine,
   swab → swab, EDTA → EDTA, coagulation/INR/APTT → citrate, fasting glucose or glucose
   tolerance → fluoride.

The endpoint returns a preset key and a reason for each test. The browser then picks the first
specimen on the form with that preset, or "no specimen" plus an offer to add the tube.

## Form contract

- `specimenCollected = true`
- `specimens` (JSON):
  `[{key, preset, typeCode?, typeDisplay?, methodCode?, methodDisplay?, siteCode?, siteDisplay?, collected?}]`
- each `selectedTests[i].specimen` is a key, or `""`.

The server takes the type, container and additive from the preset (the `typeCode` override is used
for Other) and ignores the tags when the box is unticked. The old single-specimen fields still work
when `specimens` is absent.

## Live check (2026-12-10, Sparked)

- Order for `roberts-fred` to Bathurst Pathology: FBC, TSH and Urine MCS.
- Specimen collected, with S1 EDTA and S2 SST. S2 copied the venepuncture method from S1.
- Submit was blocked until the tags were confirmed.
- The bundle had two Specimens:
  - Whole blood with container 706052002 and additive EDTK;
  - Serum with container 1344963002 and additive SST.
- FBC → S1, TSH → S2, and Urine MCS had no `specimen`.
- Sent as requisition **26-127051**.
- The airport board details show Whole blood specimen ✔, Serum specimen ✔ and "-" for urine.
