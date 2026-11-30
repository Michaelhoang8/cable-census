# Cable Census

Find a minimum-cost spanning forest and inspect the alternatives. Cable Census classifies every link by its role across all optimal forests, computes the consequence of requiring or removing it, and shows the actual replacement choices.

![Cable Census network workbench](workbench.png)

## Run

```sh
python run.py --port 8000
```

Requires Python 3.10+; open http://127.0.0.1:8000 in a modern browser. No runtime packages, external services or CDN assets.

The network map uses persistent, keyboard-selectable links with enlarged hit areas. Forest construction animates newly selected connections; reduced-motion preferences disable the animation. Open **Edit network** for JSON editing and graph exports.

```sh
npm test
npm run check
python -m unittest discover -s tests -p 'test_*.py'
```

Development uses Node 22+. CI runs on Linux and Windows.

## Inspect the choices

The example has seven nodes, ten links and six optimal trees, all costing 14. Links `de`, `ef` and `fg` are essential; `ab`, `ac`, `bc`, `bd` and `cd` are interchangeable; `df` and `af` are excluded from every optimum.

- Removing `fg` isolates G. The remaining forest costs 12, but that is **connectivity loss**, not a cheaper substitute.
- Removing `ef` preserves connectivity at cost 18, a penalty of 4.
- Requiring `af` raises the constrained optimum to 22. Change its cost from 12 to 1 and it becomes essential in a new optimum costing 11.

Select a link using the graph or dropdown, switch among baseline/required/unavailable views, replay Kruskal's construction, change a price, or undo an edit. Import a complete network through JSON, save it, and export full evidence or a standalone SVG of the current graph view. Cost edits retain twenty undo entries.

## Meaning of the results

**Essential** links appear in every optimal forest. **Interchangeable** links appear in some but not all. **Excluded** links appear in none. These roles always refer to the current baseline input, regardless of the displayed constraint scenario.

Kruskal's algorithm orders edges by integer cost, then ASCII ID, and uses disjoint sets to avoid cycles. For each link, the analyzer runs the algorithm once without it and once with that link preselected. A removal that increases component count is a disconnection. Otherwise an increased optimum means the link is essential. If requiring a nonessential link preserves the baseline cost, it is interchangeable; otherwise it is excluded. The optimum is unique exactly when no link is interchangeable.

Every scenario stores selected edge IDs, connected components and a construction trace. For disconnected inputs, the baseline spans each existing component separately. Requiring one existing link cannot join previously disconnected input components. The independent baseline verifier checks acyclicity, spanning coverage and the cycle-property optimality condition: no omitted link can replace a more expensive edge on its selected-tree path.

The graph layout is topological, not geographic. Parallel links are distinct and drawn with offset curves. The copper edges show the partial/complete selected forest, dark highlighting marks the inspected link, and dashed lines mark an unavailable link. Scenario totals describe the completed algorithm even while an earlier construction step is displayed.

## Scope and limits

This is an undirected graph optimizer, not a routing or network-capacity simulator. A minimum spanning forest does not provide redundant paths by itself. Sensitivity covers one required or unavailable link at a time; it does not claim resilience to simultaneous failures. Input costs are abstract units, not a construction estimate.

Use 1–20 nodes and 0–80 links. Node/link IDs contain 1–16 ASCII letters, digits, underscores or hyphens, beginning with a letter. Links connect distinct known nodes, may be parallel, and have nonnegative integer costs up to 1,000,000. Arithmetic remains exact within these bounds. JSON imports are limited to 100 KB. A graph with isolated nodes and no links has a valid zero-cost forest.

The analyzer uses O(E² log E) work for all sensitivity scenarios, intentionally favoring inspectable reruns over specialized dynamic-MST algorithms. It stores bounded traces for each scenario.

## Verification

Eight Node tests cover essential/optional/excluded classifications, bridges, replacement costs, zero-cost parallel edges, disconnected graphs, isolated nodes, invalid forests, constraints and deterministic tie-breaking. Two hundred small generated multigraphs are checked by exhaustive enumeration of every candidate forest. A Python HTTP test checks the static allowlist, Host validation and response headers.

Browser checks exercised bridge failure, a required expensive edge, price changes, undo, keyboard selection, an isolated-node input and JSON/SVG exports. An independent Python enumeration found all six default optimal trees and verified every required/removal cost and classification, plus the exported SVG's ten links and seven nodes.

`core.js` owns validation, Kruskal runs, classifications and the independent verifier. `app.js` handles graph rendering, editing, replay and exports. The optional `worker.js` is available for integrations; the bounded UI runs the analyzer directly. `run.py` serves only the static app on loopback.

Algorithm background: [Princeton's minimum spanning tree material](https://algs4.cs.princeton.edu/43mst/).
