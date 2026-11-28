from __future__ import annotations

import argparse

from app.config.settings import PROJECT_ROOT, get_settings
from app.container import container
from app.repositories import KnowledgeRepository, RecruitmentRepository
from app.services import KnowledgeIngestionService


def main() -> int:
    parser = argparse.ArgumentParser(description="Man To Man Recruitment Agent")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("serve")
    ingest = subcommands.add_parser("ingest-knowledge")
    ingest.add_argument("--dry-run", action="store_true")
    ingest.add_argument("--knowledge-dir", type=str, default=None)
    args = parser.parse_args()

    if args.command == "serve":
        from app.main import run

        run()
        return 0

    settings = get_settings()
    service = KnowledgeIngestionService(
        KnowledgeRepository(container.database.client),
        container.llm,
        settings.gemini_embedding_model,
        PROJECT_ROOT.parent,
        RecruitmentRepository(container.database.client),
    )
    from pathlib import Path
    knowledge_dir = Path(args.knowledge_dir).resolve() if args.knowledge_dir else settings.knowledge_dir
    result = service.ingest(knowledge_dir, dry_run=args.dry_run)
    print(f"Completed: {result['documents']} documents, {result['chunks']} chunks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
