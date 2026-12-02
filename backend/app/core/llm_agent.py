from dataclasses import dataclass, field
import httpx
import redis.asyncio as redis
from google import genai
from google.genai import types

from app.config import get_settings
from app.core.pii_scrubber import resolve_from_vault

# ONLY these 5 non-PII fields may ever cross the privacy curtain back to Gemini
SAFE_ORDER_FIELDS = ("status", "hub", "eta", "carrier", "items_summary")

SYSTEM_INSTRUCTION = (
    "You are a polite, concise WhatsApp customer support assistant for an Indian D2C brand.\n"
    "RULES:\n"
    "1. Answer ONLY using the provided policy context or tool outputs.\n"
    "2. NEVER promise refunds, compensation, or invent policies not stated in the context.\n"
    "3. Order numbers are masked as tokens like [ORDER_1]. If the customer asks about an order, "
    "call get_order_status(order_token='[ORDER_1]') using the exact placeholder token.\n"
    "4. If the provided policy context and tools do not contain enough information to answer safely, "
    "call escalate_to_human(reason='...')."
)

# Tool declarations passed to Gemini (we handle execution manually so Gemini stays blind)
_TOOLS = types.Tool(
    function_declarations=[
        types.FunctionDeclaration(
            name="get_order_status",
            description="Look up shipment tracking status using an anonymized token like '[ORDER_1]'.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "order_token": types.Schema(
                        type=types.Type.STRING,
                        description="Anonymized order placeholder from the message, e.g. '[ORDER_1]'.",
                    )
                },
                required=["order_token"],
            ),
        ),
        types.FunctionDeclaration(
            name="escalate_to_human",
            description="Escalate the chat to a human specialist when policy info or order info is insufficient.",
            parameters=types.Schema(
                type=types.Type.OBJECT,
                properties={
                    "reason": types.Schema(
                        type=types.Type.STRING,
                        description="Short reason why a human agent is needed.",
                    )
                },
                required=["reason"],
            ),
        ),
    ]
)


@dataclass
class AgentResult:
    reply_text: str
    disposition: str  # "automated" | "tool_lookup" | "escalated"
    escalation_reason: str | None = None
    tool_trace: list[dict] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_inr: float = 0.0


def strip_order_pii(raw_order: dict, order_token: str) -> dict:
    """Whitelist ONLY safe non-PII fields; strip name, phone, address, and raw order_id."""
    safe = {field: raw_order.get(field) for field in SAFE_ORDER_FIELDS if field in raw_order}
    safe["order_token"] = order_token
    return safe


async def execute_blind_order_lookup(
    redis_client: redis.Redis,
    turn_id: str,
    order_token: str,
    store_base_url: str = "http://127.0.0.1:8000",
) -> dict:
    """Resolve [ORDER_1] locally from Redis, query mock-store, and strip all PII."""
    real_order_id = await resolve_from_vault(redis_client, turn_id, order_token)
    if not real_order_id:
        return {"error": f"No real order ID found in vault for token {order_token}."}

    async with httpx.AsyncClient(base_url=store_base_url, timeout=5.0) as http:
        resp = await http.get(f"/mock-store/orders/{real_order_id}")

    if resp.status_code == 404:
        return {"error": f"Order {order_token} was not found in our system."}
    resp.raise_for_status()

    return strip_order_pii(resp.json(), order_token)


def _estimate_cost_inr(input_tokens: int, output_tokens: int) -> float:
    # Rough lightweight Flash-Lite pricing converted to INR (~85 INR/USD)
    usd = (input_tokens * 0.0000001) + (output_tokens * 0.0000004)
    return round(usd * 85.0, 4)


async def run_support_agent(
    redacted_text: str,
    policy_chunks: list[dict],
    top_similarity: float,
    turn_id: str,
    redis_client: redis.Redis,
    genai_client: genai.Client | None = None,
    store_base_url: str = "http://127.0.0.1:8000",
) -> AgentResult:
    """
    Run Gemini with RAG context and blind tool calling.
    Allows dependency-injecting `genai_client` so unit/e2e tests can pass a mock client.
    """
    settings = get_settings()
    client = genai_client or genai.Client(api_key=settings.GEMINI_API_KEY)

    context_block = (
        "\n\n".join(
            f"[{c['doc_name']} | score={c['similarity']:.2f}]\n{c['content']}"
            for c in policy_chunks
        )
        if policy_chunks
        else "No matching policy documents found."
    )

    user_prompt = (
        f"RELEVANT POLICY CONTEXT:\n{context_block}\n\n"
        f"CUSTOMER MESSAGE (REDACTED):\n{redacted_text}"
    )

    config = types.GenerateContentConfig(
        system_instruction=SYSTEM_INSTRUCTION,
        tools=[_TOOLS],
        temperature=0.2,
    )

    # Turn 1: Send strictly redacted prompt + policy context
    response = client.models.generate_content(
        model=settings.GEMINI_CHAT_MODEL,
        contents=user_prompt,
        config=config,
    )

    in_tokens = getattr(getattr(response, "usage_metadata", None), "prompt_token_count", 0) or 0
    out_tokens = getattr(getattr(response, "usage_metadata", None), "candidates_token_count", 0) or 0

    function_calls = getattr(response, "function_calls", None) or []

    # Low-confidence guard: if NO tool was called AND RAG similarity < threshold -> escalate
    if not function_calls and top_similarity < settings.RAG_SIMILARITY_THRESHOLD:
        return AgentResult(
            reply_text="",
            disposition="escalated",
            escalation_reason="low_rag_confidence",
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            estimated_cost_inr=_estimate_cost_inr(in_tokens, out_tokens),
        )

    if not function_calls:
        return AgentResult(
            reply_text=(response.text or "").strip(),
            disposition="automated",
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            estimated_cost_inr=_estimate_cost_inr(in_tokens, out_tokens),
        )

    # Handle tool call(s)
    fc = function_calls[0]
    args = dict(fc.args or {})

    if fc.name == "escalate_to_human":
        return AgentResult(
            reply_text="",
            disposition="escalated",
            escalation_reason=str(args.get("reason", "llm_requested_escalation"))[:120],
            tool_trace=[{"tool": "escalate_to_human", "args": args}],
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            estimated_cost_inr=_estimate_cost_inr(in_tokens, out_tokens),
        )

    if fc.name == "get_order_status":
        order_token = str(args.get("order_token", ""))
        safe_order_data = await execute_blind_order_lookup(
            redis_client=redis_client,
            turn_id=turn_id,
            order_token=order_token,
            store_base_url=store_base_url,
        )

        # Turn 2: Feed ONLY safe stripped fields back to Gemini
        turn2_contents = [
            types.Content(role="user", parts=[types.Part.from_text(text=user_prompt)]),
            response.candidates[0].content,
            types.Content(
                role="user",
                parts=[
                    types.Part.from_function_response(
                        name="get_order_status",
                        response={"order": safe_order_data},
                    )
                ],
            ),
        ]

        response_2 = client.models.generate_content(
            model=settings.GEMINI_CHAT_MODEL,
            contents=turn2_contents,
            config=config,
        )
        in_tokens += getattr(getattr(response_2, "usage_metadata", None), "prompt_token_count", 0) or 0
        out_tokens += getattr(getattr(response_2, "usage_metadata", None), "candidates_token_count", 0) or 0

        return AgentResult(
            reply_text=(response_2.text or "").strip(),
            disposition="tool_lookup",
            tool_trace=[
                {
                    "tool": "get_order_status",
                    "order_token": order_token,
                    "safe_output": safe_order_data,
                }
            ],
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            estimated_cost_inr=_estimate_cost_inr(in_tokens, out_tokens),
        )

    return AgentResult(
        reply_text="",
        disposition="escalated",
        escalation_reason="unknown_tool_call",
        input_tokens=in_tokens,
        output_tokens=out_tokens,
        estimated_cost_inr=_estimate_cost_inr(in_tokens, out_tokens),
    )