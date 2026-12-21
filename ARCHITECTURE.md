# Local prototype

```mermaid
flowchart TD
  C[Python MCP client] --> A[Bearer middleware]
  A --> M[FastMCP tools]
  M --> V[Commerce rules]
  V --> D[(SQLite)]
  V --> J[Official JSON catalog]
  E[Eval token route] --> D
```

Users store a token digest, profile and cart JSON. Orders store an owner, cart snapshot, creation time and cancellation flag. The current cart contains at most one preview. Every edit clears it. Checkout rechecks eligibility, expiry and total, creates an order and clears the cart inside one write transaction. A concurrent second checkout sees an empty cart. Approval flags are client assertions. Genie still needs to collect separate human approvals and keep these decisions outside the model.

The simulator advances every 30 seconds on read. Travel assumes 20 km/h over approximate straight-line distance, using profile coordinates or a city centre. Only dataset allergen labels and egg classification are checked. Free-text allergy aliases need more work. Restaurant descriptions are omitted. SQLite serializes transactions, including reads here. Use persistent storage, configure deployment host validation, rate-limit token creation and add account authentication before public rollout.
