# Breadboard Mounting — E-R Model and Move Rule

| Item | Value |
|------|-------|
| Project | `device-manager` |
| Document | Breadboard holes, component mounting, and solidal move rule |
| Version | 1.0 |
| Date | 2026-12-18 |
| Author | Krol (Software Analyst) |
| Status | **Binding design correction** — supersedes the wire-only move rule in `circuit-simulator.md` |
| Scope | Circuit simulator frontend model, persistence, assistant/playbook compatibility, backend circuit validation |

## 1. Problem found in the live code

At `origin/main` `5ddda86`, the simulator has **no hole occupancy model**:

- `frontend/src/simulator/circuit.ts` generates breadboard ports geometrically
  from `properties.rows`, `properties.columns`, `properties.orientation`
  (`A1..J30`, rail keys `T+1..`, `T-1..`, `B+1..`, `B-1..`), but a
  `CircuitComponent` stores only `id`, `kind`, `x`, `y`, `rotation`, `label`,
  `hardware`, `pressed`, `properties`. There is no `holes` collection and no
  pin-to-hole reference.
- `breadboardMoveGroupIds(components, wires, breadboardId)` builds an adjacency
  graph **only from `wires`** and traverses it from the breadboard, excluding
  only `kind === 'board'`.
- Therefore a component visually seated on breadboard holes **without a wire to
  the breadboard is not in the move group**. Conversely, a component connected
  only by a jumper wire is moved with the breadboard even if it is not mounted
  on it. Physical mounting and electrical connectivity are conflated.
- `app/simulator/compatibility.py` validates wire endpoints against breadboard
  port names, but there is no mount/hole validation on the backend.

This is a data-model defect: the wire graph is an electrical relation and
cannot be the source of truth for physical assembly membership.

## 2. Binding E-R model (owner directive)

A breadboard owns its physical holes; each hole optionally holds an external
reference to a component pin. The reference lives on the hole, not as a copied
boolean/back-pointer on the component.

```mermaid
erDiagram
  CIRCUIT ||--|{ COMPONENT : contains
  COMPONENT ||--o| BREADBOARD : "is a (kind=breadboard)"
  BREADBOARD ||--|{ HOLE : owns
  HOLE }o--o| COMPONENT_PIN : "occupant (external ref)"
  COMPONENT ||--|{ COMPONENT_PIN : exposes
  COMPONENT_PIN ||--o{ WIRE_ENDPOINT : "electrical endpoint"
  HOLE ||--o{ WIRE_ENDPOINT : "electrical endpoint"
  WIRE }o--|| WIRE_ENDPOINT : has
```

### 2.1 Entities

- **Component:** existing `CircuitComponent` entity (`id`, `kind`, `x`, `y`,
  `rotation`, `label`, `hardware`, `pressed`, `properties`). A breadboard is a
  component with `kind: "breadboard"`.
- **BreadboardHole:** owned by one breadboard. Stable `id` equals the existing
  breadboard port key (`A1`, ..., `J30`, `T+1`, `T-1`, `B+1`, `B-1`), so
  existing wire endpoints keep working. Holds hole geometry (`row`/`column` for
  terminals; `rail`/`index` for rails) and optional occupant.
- **ComponentPinRef (external reference):** `{ componentId, portId }`, for
  example `{ "componentId": "led-1", "portId": "k" }`. It references a component
  pin; it does not nest or duplicate the component.
- **Wire / WireEndpoint:** unchanged electrical relation. A wire endpoint may
  target a component pin (`ComponentPinRef`) or a breadboard hole; wires never
  create or remove hole occupancy.

### 2.2 Shape in project JSON

The breadboard component carries its hole collection. Empty holes are
materialized from the breadboard dimensions/orientation during normalization so
the collection is always complete and inspectable.

```json
{
  "id": "breadboard-1",
  "kind": "breadboard",
  "x": 336,
  "y": 300,
  "rotation": 0,
  "properties": {
    "breadboardColor": "white",
    "rows": 10,
    "columns": 30,
    "orientation": "horizontal",
    "showLabels": true
  },
  "holes": [
    {"id": "A1", "area": "terminal", "row": 1, "column": 1, "occupant": null},
    {
      "id": "T-15",
      "area": "rail",
      "rail": "T-",
      "index": 15,
      "occupant": {"componentId": "led-1", "portId": "k"}
    }
  ]
}
```

Rules for the collection:

- Exactly one hole per valid breadboard port key; no duplicate `id`.
- `occupant` is `null` or a valid external `{componentId, portId}` reference.
- A hole has at most one occupant pin.
- A pin is seated in at most one hole.
- Only mountable components (LED, resistor, pushbutton, power) can occupy holes;
  `board` and `breadboard` cannot.
- All occupied holes of one component belong to the same breadboard; a component
  cannot straddle two breadboards.
- The hole is the single source of truth for mounting. Components must not carry
  a duplicated `mountedOn`/`breadboardId` field that can diverge.

### 2.3 Indexing / query helpers

- `breadboardHoles(component)` returns the hole collection for a breadboard.
- `holeById(breadboard, holeId)` returns one hole.
- `mountedComponentIds(breadboard)` returns the distinct, existing, mountable
  `componentId` values referenced by non-null `occupant` references.
- `componentMount(components, componentId)` derives the current mount by
  querying holes; it is not persisted separately.

## 3. Binding move rule

When the user drags a breadboard:

1. The move group is **exactly**
   `{breadboardId} ∪ mountedComponentIds(breadboard)`.
2. **Wires are not traversed** to expand the group. A component connected only
   by a wire remains in place and its wire stretches; it does not move with the
   breadboard unless it also occupies a hole on it.
3. A mounted component moves even with zero wires connected to it.
4. Microcontroller boards (`kind === "board"`) and other breadboards never move
   with the dragged breadboard.
5. All members move by the same snapped delta; hole `id`s and `occupant`
   references stay unchanged. Wires with both endpoints in the group translate
   their bends; boundary wires stretch. The move is one undo step.
6. Dragging a non-breadboard component moves only that component. If it is
   seated, dragging detaches its pin references; if dropped on valid free holes
   of a breadboard, it seats there. Hit-test geometry is used **only** at drop
   time to decide which holes to occupy; geometry/overlap must never infer
   membership at move time.
7. Tooltip/ARIA/toast copy must say the group includes mounted components, for
   example `Breadboard spostata con N componenti montati` (or the agreed
   singular/plural equivalent); existing `collegati` wording must not imply
   wire-only membership.

## 4. Operations and invariants

- `seatComponent(componentId, breadboardId, placements)` validates all
  `{portId, holeId}` pairs atomically: hole exists and is free, pin exists on
  the component, component mountable, all holes on one breadboard, no duplicate
  pin/hole assignments. On failure, no hole is changed.
- `unseatComponent(componentId)` removes all occupant references for that
  component; used when a component is dragged off its breadboard or deleted.
- Deleting a component removes its occupant references from all holes.
- Applying `updateWidgetProperties` to a breadboard rebuilds the hole collection
  for the new rows/columns/orientation, preserving occupancy whose `id` still
  exists and dropping/detaching occupancy for removed holes (independent
  placement; component stays at its coordinates).
- `normalizeCircuitState` materializes holes for existing projects that do not
  have them, preserving components, wires, positions and unknown/valid
  properties. Starter circuits load with all holes empty unless their components
  are explicitly seated.
- Dangling occupant references (missing component or pin) are invalid data and
  must be reported/repaired during normalization, never silently kept.

## 5. Implementation impact (handoff to Rep)

1. **Types (`frontend/src/simulator/types.ts`):** add `BreadboardHole` and
   `ComponentPinRef`; add optional `holes?: BreadboardHole[]` to
   `CircuitComponent` (or a breadboard-specific intersection type).
2. **Pure model (`frontend/src/simulator/circuit.ts`):**
   - hole materialization from dimensions/orientation;
   - `seatComponent`, `unseatComponent`, `mountedComponentIds`;
   - rewrite `breadboardMoveGroupIds` to accept components (and breadboard id)
     and use hole occupants only; remove wire traversal from membership;
   - update `normalizeCircuitState` migration/materialization.
3. **Canvas (`frontend/src/simulator/CircuitCanvas.tsx`):**
   - on drop of a non-breadboard component over a breadboard, compute candidate
     hole positions geometrically and call `seatComponent`; on drag-off/cancel
     unseat as specified;
   - on breadboard pointer-down, use the hole-based move group; keep one undo
     step and existing wire/bend translation behaviour;
   - render seated pins aligned to their hole coordinates.
4. **Backend (`app/simulator/compatibility.py`):** validate optional `holes`
   for breadboards (known hole IDs for current rows/columns/orientation, unique
   hole IDs, occupant references existing mountable component pin, no duplicate
   pin, single breadboard per component). Keep accepting legacy circuit JSON
   with no `holes` field.
5. **Assistant/Playbook schemas (`app/assistant/schemas.py` and circuit
   validation):** either accept optional valid `holes` on breadboard components
   in `AssistantComponent`/`AssistantCircuit` or normalize them out on input
   and recreate empty holes on apply; never reject a saved project because it
   carries hole references. `AssistantComponent` currently uses
   `extra="forbid"`, so this must be handled explicitly.
6. **Tests (mandatory):**
   - unit: mounted component with no wires moves with board; wire-only external
     component does not move; mounted + wired component included once; board and
     other breadboard excluded; multiple seated components; hole IDs and
     occupants unchanged after move; seat/unseat atomic failures; migration of
     old project without `holes`; dimensions/orientation rebuild;
   - UI: drag breadboard with a seated unwired LED moves it exactly; wire-only
     LED stays and wire stretches; ESP board stays; undo restores all;
   - backend: reject dangling/duplicate/cross-board occupant, accept valid
     holes and legacy no-holes circuit; assistant input with holes validates.
7. **Docs:** update `.docs/analysis/circuit-simulator.md` and UX/prototype
   references to the hole-based rule; supersede the old wire-connected cluster
   description.

## 6. Acceptance criteria

- [ ] A component seated in a breadboard hole with **no wire** moves with the
  breadboard by the same delta.
- [ ] A component connected to a breadboard **only by a wire** stays in place;
  the wire stretches to the moved breadboard.
- [ ] A mounted component with wires to external components moves; boundary
  wires stretch, internal wires keep shape.
- [ ] Microcontroller board, other breadboards and unrelated components never
  move with the dragged breadboard.
- [ ] Project reload/promotion preserves hole occupancy; legacy projects load
  unchanged with generated empty holes.
- [ ] Backend rejects invalid hole references and duplicate occupancy; valid
  projects and assistant proposals still validate.
- [ ] Tests above are green in CI and the live UI matches this rule.
