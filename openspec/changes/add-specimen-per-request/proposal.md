---
id: add-specimen-per-request
type: proposal
status: draft
created: 2026-12-10
---

# Proposal: Tag Each Pathology Request with Its Specimen (Tube)

## Problem

When "Specimen collected?" is ticked, the order form creates **one** Specimen and attaches it to
**every** pathology ServiceRequest. Real collections use several tubes. For example, a full blood
count needs EDTA whole blood (lavender top), while TSH needs serum (gold top, SST). They cannot
share a specimen, so the bundle misstates what was collected for each test.

## Proposed Change

1. **The trigger is unchanged.**
   - "Specimen collected?" still switches the specimen pathway on.
   - Unticked is the usual path: the collection centre collects, and the form behaves as today.
2. **Specimens are tubes.**
   - When ticked, the form shows a Specimens list, with **+ Add specimen** offering presets for
     the common containers: EDTA, SST, lithium heparin, sodium citrate, fluoride oxalate, urine
     container, swab, and Other.
   - A preset fills `Specimen.type` (from the AU `specimen-type-1` value set),
     `Specimen.container.type` (SNOMED) and `container.additive` (HL7 v2-0371).
   - The collection method, body site and collected time stay editable. A new tube copies them
     from the previous one.
3. **Each test is tagged to one specimen, or to none.**
   - When the pathway is on, the pathology tests list has a Specimen column.
   - A test may stay tubeless ("no specimen (collection centre)").
4. **Suggestions, which the user confirms.** The tag is suggested, in this order:
   1. a curated list of usual tubes, keyed by the test's SNOMED code;
   2. SNOMED's *has specimen* attribute (116686009), from Ontoserver;
   3. a hint in the test name (serum, urine, swab, coagulation…).
   - If the suggested tube is not on the form, the test suggests "no specimen" and offers
     **+ Add <tube>**.
   - Suggested tags are marked, with the reason, until confirmed with ✓, with a dropdown change
     or with **Accept all suggestions**.
   - Submit is blocked while any tag is unconfirmed.
5. **Bundle.**
   - One Specimen per tube, with `status = available`.
   - Each ServiceRequest references only its own tube. A tubeless test has no `specimen`.

## Out of Scope

- Specimens that are not yet collected (`status = unavailable`).
- One test drawing on several specimens.
- Dragging tests between tubes.
- Radiology.
