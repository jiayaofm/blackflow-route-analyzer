"""Evidence-backed item layouts. No memory access, no planner writes."""
from __future__ import annotations

from typing import Any, Dict, Optional

# Source record observed through RoguelikeTopicTable.details item dictionary.
SOURCE_LAYOUTS: Dict[str, Dict[str, Any]] = {
    "RoguelikeGameItemData": {
        "role": "source-record",
        "fields": {
            "itemId": {"offset": "0x10", "evidence": "raw itemId matched query key"},
            "rawName": {"offset": "0x18", "evidence": "raw name string"},
            "rawDescription": {"offset": "0x20", "evidence": "raw background/description string"},
        },
        "nameField": "rawName",
        "descriptionField": "rawDescription",
        "mechanicalEffects": "unknown; raw +0x20 is background/description, not tactical text",
        "status": "verified-by-saved-samples",
    },
    # This is an output ViewModel layout, not the source item record.
    "RoguelikeTopicItemModel": {
        "role": "output-viewmodel",
        "fields": {
            "usage": {"offset": "0x10"},
            "shortUsage": {"offset": "0x18"},
            "id": {"offset": "0x20"},
            "name": {"offset": "0x28"},
            "description": {"offset": "0x30"},
        },
        "status": "separate-output-layout-not-used-as-source",
    },
}


def layout_for(class_name: Optional[str]) -> Optional[Dict[str, Any]]:
    if not class_name:
        return None
    return SOURCE_LAYOUTS.get(class_name)


def is_source_record(class_name: Optional[str]) -> bool:
    layout = layout_for(class_name)
    return bool(layout and layout.get("role") == "source-record")
