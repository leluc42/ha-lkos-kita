"""Regression guard for the orphaned-entity cleanup documentation.

Part (2) of the device-name/orphan-entity fix deliberately does NOT add
automatic entity/device cleanup (see README + CHANGELOG 0.6.2 for the
reasoning: coordinator._ensure_children() can non-fatally return an
empty children list on a transient API error, which would make an
automatic "not currently produced -> remove" cleanup unsafe for
multi-child accounts). This test only guards that the manual-cleanup
instructions actually exist in the README, so the documented fix can't
silently regress/disappear in a future edit.
"""
from pathlib import Path

README = Path(__file__).resolve().parent.parent / "README.md"


def test_readme_documents_manual_orphaned_entity_cleanup():
    text = README.read_text(encoding="utf-8")
    assert "Verwaiste Entities" in text
    assert "Geräte & Dienste" in text
    assert "Entitäten" in text
    # Must explain WHY no automatic cleanup is implemented, not just how
    # to delete entities - otherwise a future edit could silently turn
    # this into an unconditional "just delete it" doc.
    assert "_ensure_children" in text
