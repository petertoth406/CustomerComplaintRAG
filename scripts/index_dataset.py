"""Standalone, sequential page/configuration embedding runner (standard library only)."""

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter
from urllib.error import HTTPError
from urllib.request import Request, urlopen

CONFIGS = ["structural_hr_v1", "fixed_500_100_v1", "fixed_1000_200_v1"]


def request_api(api_url, path, payload, timeout):
    body = json.dumps(payload).encode("utf-8") if payload is not None else None
    request = Request(api_url.rstrip("/") + "/api/v1/" + path,
                      data=body, headers={"Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=timeout) as response:
            return json.load(response)
    except HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")[:2000]
        raise RuntimeError(f"HTTP {error.code}: {detail}") from error


def parse_page(value):
    if value == "levelek":
        return None
    number = value.removeprefix("levelek")
    if not number.isdigit() or int(number) < 1:
        raise argparse.ArgumentTypeError("Oldal: levelek, levelek12 vagy 12.")
    return int(number)


def run(api_url, log_path, *, pages=None, configs=None, timeout=3600, reuse_existing=False, dry_run=False):
    if pages is None:
        statistics = request_api(api_url, "statistics", None, timeout)
        pages = [page["page_id"] for page in statistics["pages"] if page["processing_status"] == "processed"]
    pages = list(dict.fromkeys(pages))
    configs = list(dict.fromkeys(configs or CONFIGS))
    if not pages:
        raise ValueError("Az API-n nincs feldolgozott oldal. Előbb exportáld/csatold a kiválasztott állományt.")
    total = len(pages) * len(configs)
    print(f"{api_url} | {len(pages)} oldal × {len(configs)} konfiguráció = {total} kérés", flush=True)
    if dry_run:
        print("Próba: embeddingkérés nem indult.", flush=True)
        return {"successful": 0, "failed": 0, "total": total}
    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    successful = failed = step = 0
    with log_path.open("a", encoding="utf-8") as log:
        for page in pages:
            for config in configs:
                step += 1
                name = "levelek" if page is None else f"levelek{page}"
                payload = {"page_id": page, "chunk_config_ids": [config], "reuse_existing": reuse_existing}
                print(f"[{step}/{total}] {name} | {config} | indul…", flush=True)
                event = {"at": datetime.now(timezone.utc).isoformat(), "step": step, "total": total,
                         "page": name, "chunk_config_id": config, "request": payload}
                started = perf_counter()
                try:
                    result = request_api(api_url, "preprocessing/embeddings", payload, timeout)
                    event.update(status="ok", response=result)
                    successful += 1
                    message = f"kész | új: {result.get('embedded_count', '?')} | újrahasznált: {result.get('reused_count', '?')}"
                except (OSError, ValueError, RuntimeError) as error:
                    event.update(status="error", error=str(error))
                    failed += 1
                    message = f"HIBA: {error} — folytatás a következő kéréssel"
                event["elapsed_seconds"] = round(perf_counter() - started, 2)
                log.write(json.dumps(event, ensure_ascii=False) + "\n")
                log.flush()
                print(f"[{step}/{total}] {name} | {config} | {event['elapsed_seconds']:.1f} mp | {message}", flush=True)
    print(f"Befejezve. Sikeres: {successful}, hibás: {failed}. Napló: {log_path}", flush=True)
    return {"successful": successful, "failed": failed, "total": total}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:8002")
    parser.add_argument("--pages", nargs="+", type=parse_page, help="Például: levelek 1 12 29. Alapesetben az API statisztikájából.")
    parser.add_argument("--chunk-config-ids", nargs="+", choices=CONFIGS)
    parser.add_argument("--log", type=Path, default=Path(os.getenv("OUTPUT_DIR", "scripts")) / "index_progress.jsonl")
    parser.add_argument("--timeout", type=float, default=3600, help="Időkorlát kérésenként, másodpercben.")
    parser.add_argument("--reuse-existing", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("Az időkorlát legyen pozitív.")
    try:
        result = run(args.api_url, args.log, pages=args.pages, configs=args.chunk_config_ids,
                     timeout=args.timeout, reuse_existing=args.reuse_existing, dry_run=args.dry_run)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"Hiba: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Megszakítva. Újraindításkor használható a --reuse-existing kapcsoló.\n")
    if result["failed"]:
        parser.exit(1)  # Report failures only after all page/configuration pairs were attempted.


if __name__ == "__main__":
    main()
