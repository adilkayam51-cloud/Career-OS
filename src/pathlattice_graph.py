"""Validate the separate canonical public-signal graph, not legacy workbook edges."""
import json
from pathlib import Path
from hashlib import sha256

def load_graph(path,registry):
    raw=Path(path).read_bytes()
    g=json.loads(raw)
    if g["schema_name"]!="PathLattice_Canonical_Public_Signals" or g["schema_version"]!="1.1.0":
        raise ValueError("unexpected canonical graph schema")
    expected={s["Signal ID"]:(s["Canonical Name"],float(s["Weight %"])) for s in registry["signals"]}
    got={s["signal_id"]:(s["name"],float(s["weight_pct"])) for s in g["signals"]}
    if expected!=got or len(g["signals"])!=20: raise ValueError("signal graph/workbook mismatch")
    sources={s["Source ID"]:s["Source"] for s in registry["sources"]}
    if sources!={s["source_id"]:s["name"] for s in g["source_registry"]} or len(g["source_registry"])!=100:
        raise ValueError("source graph/workbook mismatch")
    edges=g["directed_signal_edges"]
    keys={(e["from"],e["to"],e["type"]) for e in edges}
    if len(edges)!=36 or len(keys)!=36 or any(a not in expected or b not in expected or a==b or not t for a,b,t in keys):
        raise ValueError("invalid canonical graph edges")
    return dict(canonical_edges=edges,graph_sha256=sha256(raw).hexdigest(),graph_schema=g["schema_version"],
                graph_signals=g["signals"],graph_sources=g["source_registry"])
def relationship_context(registry,observations):
    """Graph metadata provides permitted analytical links, not evidence of causality."""
    seen={r["signal"] for r in observations}
    edges=registry.get("canonical_edges") or []
    return {"graph_loaded":registry.get("canonical_edges") is not None,
        "edges_registered":len(edges),
        "edges_with_both_signals_observed":[e for e in edges if e["from"] in seen and e["to"] in seen],
        "missing_signals":sorted({s["Signal ID"] for s in registry["signals"]}-seen),
        "interpretation":"Both signals present is coverage only; no causal relationship or weighted score inferred."}
