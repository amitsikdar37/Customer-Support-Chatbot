import asyncio
import json
from pathlib import Path

from google import genai
from google.genai import types
from sqlalchemy import text

from app.config import get_settings
from app.db.postgres import close_db, get_session_factory, init_db

_POLICIES_PATH = Path(__file__).resolve().parent.parent / "data" / "policies.json"


async def seed_policies() -> int:
    """
    Load 10 D2C policies, generate 768-dim Gemini embeddings, and store them in policy_chunks.
    Safe to re-run: skips seeding if rows already exist.
    """
    settings = get_settings()
    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY == "your_key_here":
        raise RuntimeError("GEMINI_API_KEY is missing in .env! Add your key before running seed.py.")

    await init_db()
    session_factory = get_session_factory()

    async with session_factory() as session:
        count_res = await session.execute(text("SELECT COUNT(*) FROM policy_chunks"))
        existing = count_res.scalar_one()
        if existing > 0:
            print(f"[seed] policy_chunks already has {existing} rows. Skipping.")
            return 0

        with _POLICIES_PATH.open("r", encoding="utf-8") as f:
            policies: list[dict] = json.load(f)

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        contents = [p["content"] for p in policies]

        print(f"[seed] Embedding {len(policies)} policy chunks with {settings.GEMINI_EMBED_MODEL}...")
        embed_resp = client.models.embed_content(
            model=settings.GEMINI_EMBED_MODEL,
            contents=contents,
            config=types.EmbedContentConfig(
                task_type="RETRIEVAL_DOCUMENT",
                output_dimensionality=768,
            ),
        )

        insert_sql = text(
            """
            INSERT INTO policy_chunks (doc_name, category, content, embedding)
            VALUES (:doc_name, :category, :content, CAST(:embedding AS vector))
            """
        )

        for policy, emb in zip(policies, embed_resp.embeddings):
            await session.execute(
                insert_sql,
                {
                    "doc_name": policy["doc_name"],
                    "category": policy["category"],
                    "content": policy["content"],
                    "embedding": json.dumps(list(emb.values)),
                },
            )

        await session.commit()
        print(f"[seed] Inserted {len(policies)} policy chunks into frontdesk.policy_chunks.")
        return len(policies)


async def _main() -> None:
    try:
        await seed_policies()
    finally:
        await close_db()


if __name__ == "__main__":
    asyncio.run(_main())