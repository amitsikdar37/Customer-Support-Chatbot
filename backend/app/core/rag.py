import json
from dataclasses import dataclass

from google import genai
from google.genai import types
from sqlalchemy import text

from app.config import get_settings
from app.db.postgres import get_session_factory


@dataclass
class RagResult:
    chunks: list[dict]
    top_score: float


async def retrieve_policies(
    redacted_text: str,
    top_k: int = 3,
    genai_client: genai.Client | None = None,
) -> RagResult:
    """
    1. Embed the ALREADY-REDACTED customer text using gemini-embedding-001 (RETRIEVAL_QUERY).
    2. Find the top 3 closest policy chunks in Postgres via pgvector cosine similarity.
    3. Keep only chunks with similarity >= RAG_SIMILARITY_THRESHOLD (0.65),
       while still returning the raw top_score for audit logging.
    """
    settings = get_settings()
    client = genai_client or genai.Client(api_key=settings.GEMINI_API_KEY)

    embed_resp = client.models.embed_content(
        model=settings.GEMINI_EMBED_MODEL,
        contents=redacted_text,
        config=types.EmbedContentConfig(
            task_type="RETRIEVAL_QUERY",
            output_dimensionality=768,
        ),
    )
    query_vec = json.dumps(list(embed_resp.embeddings[0].values))

    sql = text(
        """
        SELECT
            id,
            doc_name,
            category,
            content,
            1 - (embedding <=> CAST(:query_vec AS vector)) AS similarity
        FROM policy_chunks
        ORDER BY embedding <=> CAST(:query_vec AS vector)
        LIMIT :top_k
        """
    )

    async with get_session_factory()() as session:
        result = await session.execute(sql, {"query_vec": query_vec, "top_k": top_k})
        rows = result.mappings().all()

    if not rows:
        return RagResult(chunks=[], top_score=0.0)

    top_score = float(rows[0]["similarity"])
    threshold = settings.RAG_SIMILARITY_THRESHOLD

    qualified = [
        {
            "id": row["id"],
            "doc_name": row["doc_name"],
            "category": row["category"],
            "content": row["content"],
            "similarity": float(row["similarity"]),
        }
        for row in rows
        if float(row["similarity"]) >= threshold
    ]

    return RagResult(chunks=qualified, top_score=round(top_score, 4))