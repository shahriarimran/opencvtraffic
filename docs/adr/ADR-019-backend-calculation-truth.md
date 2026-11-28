# ADR-019: Backend calculation source of truth

Status: Accepted

The Python analytical and engineering core is authoritative. The frontend
edits inputs and renders API outputs; it contains no duplicated traffic,
capacity, PCU, cycle, or green-allocation formulas.
