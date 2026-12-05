# Runtime shadow 001

Experimental, isolated from the active campaign. Does not modify the queue, dispatch, reports, production, or approval gates. The original protocol and owner decisions remain authoritative. The compiler checks source/campaign, GTIN, due date, ticket and peer reference before producing per-role packets. Actual report existence and current blob SHA must be verified again before agent writes. Future decisions are included conservatively until explicitly indexed; examples are not evidence.

Run from repository root:

    node --test catalog-engine/piloto-001/agentes/runtime/context-core.test.mjs
    node catalog-engine/piloto-001/agentes/runtime/compile-context.mjs catalog-engine/piloto-001/agentes/runtime-shadow

Compare packet sizes and gate coverage, verify fresh references, and run existing reducer tests before any activation. Shadow packets are not authoritative and must never be committed as evidence. Known limitation: role selection is coarse, not yet per-ticket relevance ranking; no model quality or throughput measurement has been made. No changes to production, paid services or existing workflow.
