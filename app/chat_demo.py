
import argparse
import json
import sys
from dataclasses import asdict

from app.services.conversation_service import CHAT_CHUNK_CONFIG_ID, ConversationService, TurnExchange
from app.services.semantic_backend import SemanticBackendError
from app.services.semantic_search_service import SemanticSearchService


FIRST_QUESTION = "A szerviz elutasította a mosógépem garanciális javítását. Mit tehetek?"
FOLLOW_UP = "És számíthatok kártérítésre?"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare-index", action="store_true", help=f"Szinkronizálja a {CHAT_CHUNK_CONFIG_ID} indexet.")
    parser.add_argument("--question", default=FIRST_QUESTION)
    parser.add_argument("--follow-up", default=FOLLOW_UP)
    args = parser.parse_args()

    search = SemanticSearchService()
    try:
        if args.prepare_index:
            pages = search.file_repository.document_pages()
            if not pages:
                raise ValueError("Nem található kanonikus panaszállomány az OUTPUT_DIR alatt.")
            config = search.chunk_config_registry.get(CHAT_CHUNK_CONFIG_ID)
            summaries = []
            for number, page in enumerate(pages, start=1):
                summaries.append(search.embed_page(page, config, reuse_existing=True))
                if number % 10 == 0 or number == len(pages):
                    print(f"{number}/{len(pages)} oldal indexelve.", file=sys.stderr, flush=True)
            result = {
                "chunk_config_id": CHAT_CHUNK_CONFIG_ID,
                "pages": len(pages),
                "embedded_count": sum(item.embedded_count for item in summaries),
                "reused_count": sum(item.reused_count for item in summaries),
            }
        else:
            conversation = ConversationService(search)
            first = conversation.answer(args.question)
            second = conversation.answer(args.follow_up, [TurnExchange(first.question, first.answer)])
            result = {"turns": [asdict(first), asdict(second)]}
    except (OSError, SemanticBackendError, ValueError) as error:
        parser.exit(1, f"{error}\n")

    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
