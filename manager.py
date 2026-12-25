"""Zero-code-edit CLI manager for adding/removing sources and viewing status."""

from __future__ import annotations

import argparse
from pathlib import Path

from state import StateDB

SOURCES_FILE = Path("sources.txt")


def _load_lines() -> list[str]:
    if not SOURCES_FILE.exists():
        SOURCES_FILE.write_text(
            "# यहाँ एक लाइन में एक YouTube चैनल URL, वेबसाइट URL, या चैनल का नाम लिखें।\n",
            encoding="utf-8",
        )
    return SOURCES_FILE.read_text(encoding="utf-8").splitlines()


def add_source(value: str) -> None:
    clean = value.strip()
    if not clean:
        print("खाली नाम या URL नहीं जोड़ा जा सकता।")
        return
    lines = _load_lines()
    existing = {line.strip().lower() for line in lines if line.strip() and not line.strip().startswith("#")}
    if clean.lower() in existing:
        print(f"पहले से मौजूद है: {clean}")
        return
    lines.append(clean)
    SOURCES_FILE.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"जोड़ दिया गया: {clean}")


def remove_source(value: str) -> None:
    target = value.strip().lower()
    lines = _load_lines()
    new_lines = [line for line in lines if line.strip().lower() != target]
    if len(new_lines) == len(lines):
        print(f"नहीं मिला: {value}")
        return
    SOURCES_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    print(f"हटा दिया गया: {value}")


def list_sources() -> None:
    lines = _load_lines()
    active = [line.strip() for line in lines if line.strip() and not line.strip().startswith("#")]
    if not active:
        print("sources.txt अभी खाली है। जोड़ने के लिए चलाएँ: python manager.py add \"नाम या URL\"")
        return
    print("सक्रिय सोर्स:")
    for idx, item in enumerate(active, 1):
        print(f"  {idx}. {item}")


def show_status() -> None:
    db = StateDB()
    summary = db.get_summary()
    db.close()
    print("बॉट स्थिति:")
    print(f"  ट्रैक किए गए वीडियो: {summary['total_videos_tracked']}")
    print(f"  कुल पोस्ट रिकॉर्ड: {summary['total_posts_recorded']}")
    print(f"  आज की पोस्ट (UTC): {summary['posts_today_utc']}")


def main() -> None:
    parser = argparse.ArgumentParser(description="AutoClip Bot को बिना कोड छुए मैनेज करें")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="नया YouTube चैनल URL, वेबसाइट URL, या नाम जोड़ें")
    p_add.add_argument("value", help="URL या नाम")

    p_rem = sub.add_parser("remove", help="कोई सोर्स हटाएँ")
    p_rem.add_argument("value", help="URL या नाम")

    sub.add_parser("list", help="सभी सक्रिय सोर्स देखें")
    sub.add_parser("status", help="बॉट की प्रोग्रेस देखें")

    args = parser.parse_args()
    if args.command == "add":
        add_source(args.value)
    elif args.command == "remove":
        remove_source(args.value)
    elif args.command == "list":
        list_sources()
    elif args.command == "status":
        show_status()


if __name__ == "__main__":
    main()
