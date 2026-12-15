"""Read-only PathLattice workbook registry loader. No private CareerOS inputs."""
from pathlib import Path
from hashlib import sha256

def load_registry(path):
    from openpyxl import load_workbook
    path=Path(path)
    book=load_workbook(path,read_only=True,data_only=True)
    def rows(sheet):
        data=iter(book[sheet].values)
        keys=next(data)
        return [dict(zip(keys,r)) for r in data if r[0] is not None]
    try:
        sources=rows("100 Global Sources")
        signals=rows("Canonical Signal Registry")
        parameters=rows("50 Parameter Library")
        mapping=rows("Legacy Signal Mapping")
        legacy_edges=rows("Relationships")
        ids=[s["Source ID"] for s in sources]
        canonical=[s["Signal ID"] for s in signals]
        if len(ids)!=100 or len(set(ids))!=100:
            raise ValueError("expected 100 unique source IDs")
        if len(canonical)!=20 or len(set(canonical))!=20:
            raise ValueError("expected 20 unique canonical signals")
        if len(parameters)!=50 or sum(float(s["Weight %"]) for s in signals)!=100:
            raise ValueError("registry parameter or weight mismatch")
        if {s["Schema Version"] for s in signals}!={"1.0.0-architecture"}:
            raise ValueError("unsupported canonical schema")
        if len(legacy_edges)!=35:
            raise ValueError("unexpected legacy graph")
        # Legacy source IDs must never be used as canonical signal mappings directly.
        return dict(sources=sources,signals=signals,parameters=parameters,
                    legacy_mapping=mapping,legacy_edges=legacy_edges,
                    canonical_edges=None,workbook_sha256=sha256(path.read_bytes()).hexdigest(),
                    schema="1.0.0-architecture")
    finally:
        book.close()
