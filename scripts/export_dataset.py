"""List canonical cases and export an explicitly selected, isolated dataset.

Run with: python -m scripts.export_dataset --help
Exporting does not certify that the selected text is free of personal data.
"""

import argparse
import csv
import json
import re
import tempfile
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path

from app.core.config import OUTPUT_DIR
from app.models.document import CanonicalDocument, Message, join_message_text
from app.models.source_page import SourcePage
from app.repositories.file_repository import FileRepository

MESSAGE_LABELS = {"complaint": "PANASZ", "answer": "CÉGES VÁLASZ", "answer_reference": "VÁLASZHIVATKOZÁS"}


def _check_destination(source: Path, destination: Path, *, allow_existing: bool = False) -> None:
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ValueError("A cél és a forrás nem lehet azonos, sem egymás része.")
    if destination.exists() and not allow_existing:
        raise ValueError(f"A cél már létezik; válassz új útvonalat: {destination}")


def list_cases(source: Path, destination: Path, *, answered_only: bool = False, overwrite: bool = False) -> int:
    source, destination = source.resolve(), destination.resolve()
    _check_destination(source, destination, allow_existing=overwrite)
    files = FileRepository(source)
    pages = files.document_pages()
    if not pages:
        raise ValueError("Nem találhatók kanonikus documents.jsonl fájlok.")
    rows = []
    for page in pages:
        for record in files.load_document_records(page):
            if not answered_only or record.answer_status == "answered":
                rows.append({
                    "document_id": record.document_id,
                    "source_page": record.source_page,
                    "answer_status": record.answer_status,
                    "characters": len(record.text),
                    "preview": " ".join(record.text.split())[:200],
                    "full_text": "\n\n".join(
                        f"{MESSAGE_LABELS[message.type]}\n{message.text}" for message in record.messages
                    ),
                    "source_url": record.source_url,
                    "message_urls": "\n".join(dict.fromkeys(
                        message.url for message in record.messages if message.url
                    )),
                })
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w" if overwrite else "x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=[
            "document_id", "source_page", "answer_status", "characters", "preview", "full_text",
            "source_url", "message_urls",
        ])
        writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def export_cases(source: Path, selection: Path, destination: Path) -> dict:
    source, destination = source.resolve(), destination.resolve()
    _check_destination(source, destination)
    ids = json.loads(selection.read_text(encoding="utf-8-sig"))
    if not isinstance(ids, list) or not ids or any(not isinstance(value, str) for value in ids):
        raise ValueError("A kiválasztás legyen dokumentumazonosítók nem üres JSON-listája.")
    if len(ids) != len(set(ids)):
        raise ValueError("A kiválasztás duplikált dokumentumazonosítókat tartalmaz.")
    wanted = set(ids)
    pages = set()
    for document_id in ids:
        if not re.fullmatch(r"complaint:levelek(?:[1-9]\d*)?:\d{4,}", document_id):
            raise ValueError(f"Érvénytelen dokumentumazonosító: {document_id}")
        pages.add(SourcePage.from_name(document_id.split(":")[1]))

    files = FileRepository(source)
    selected = {}
    found = set()
    metadata = {}
    statuses = Counter()
    for page in sorted(pages, key=lambda value: value.page_id or 0):
        documents = []
        for record in files.load_document_records(page):
            if record.document_id not in wanted:
                continue
            if record.document_id in found:
                raise ValueError(f"Duplikált forrásrekord: {record.document_id}")
            expected_id = f"complaint:{page.name}:{record.document_index:04d}"
            if (record.source_page != page.name or record.source_page_id != page.page_id
                    or record.document_id != expected_id):
                raise ValueError(f"Ellentmondó dokumentumazonosítók: {record.document_id}")
            document = CanonicalDocument(
                **record.model_dump(exclude={"messages", "answer_status"}),
                messages=[Message(**message.model_dump()) for message in record.messages],
            )
            if document.text != join_message_text(document.messages) or record.answer_status is None:
                raise ValueError(f"Hiányos vagy eltérő kanonikus szöveg: {record.document_id}")
            documents.append(document)
            found.add(record.document_id)
            statuses[record.answer_status] += 1
        selected[page] = sorted(documents, key=lambda value: value.document_index)
        path = files.page_dir(page) / "source.json"
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            # Do not copy arbitrary extra metadata from the full source dataset.
            metadata[page] = {key: raw[key] for key in (
                "source_url", "content_type", "downloaded_at", "content_sha256",
            ) if key in raw}
    missing = wanted - found
    if missing:
        raise ValueError("Nem található ügy: " + ", ".join(sorted(missing)))

    destination.parent.mkdir(parents=True, exist_ok=True)
    # Validate everything before creating the final directory. No overwrite mode:
    # an existing chat database, chunks or old documents must never be carried over.
    with tempfile.TemporaryDirectory(prefix="dataset-export-", dir=destination.parent) as temporary:
        staging = Path(temporary) / "output"
        exported = FileRepository(staging)
        hashes = {}
        for page, documents in selected.items():
            path = exported.save_documents(page, documents)
            hashes[path.relative_to(staging).as_posix()] = sha256(path.read_bytes()).hexdigest()
            if page in metadata:
                (exported.page_dir(page) / "source.json").write_text(
                    json.dumps(metadata[page], ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
                )
        manifest = {
            "schema_version": "1.0",
            "exported_at": datetime.now(timezone.utc).isoformat(),
            "document_count": len(found),
            "page_count": len(selected),
            "answer_statuses": dict(statuses),
            "document_ids": sorted(found),
            "sha256": hashes,
            "privacy_review": "Manual review required; export does not certify anonymization.",
        }
        (staging / "dataset_manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
        )
        staging.rename(destination)
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    inventory = commands.add_parser("list", help="Ügylista CSV-ben a kézi kiválasztáshoz.")
    inventory.add_argument("--source", type=Path, default=OUTPUT_DIR)
    inventory.add_argument("--output", type=Path, default=Path("scripts/candidates.csv"))
    inventory.add_argument("--answered-only", action="store_true")
    inventory.add_argument("--overwrite", action="store_true", help="A meglévő jelöltlista felülírása.")
    export = commands.add_parser("export", help="Csak a JSON-listában kiválasztott ügyek exportja.")
    export.add_argument("--source", type=Path, default=OUTPUT_DIR)
    export.add_argument("--selection", type=Path, default=Path("scripts/selection.json"))
    export.add_argument("--destination", type=Path, default=Path("submission/output"))
    args = parser.parse_args()
    try:
        if args.command == "list":
            count = list_cases(args.source, args.output, answered_only=args.answered_only, overwrite=args.overwrite)
            print(f"{count} ügy: {args.output}")
        else:
            result = export_cases(args.source, args.selection, args.destination)
            print(f"{result['document_count']} ügy exportálva: {args.destination}")
            print("A kiválasztott teljes szövegek kézi adatvédelmi ellenőrzése még szükséges.")
    except (OSError, ValueError) as error:
        parser.exit(1, f"Hiba: {error}\n")


if __name__ == "__main__":
    main()
