"""Task for pre-filtering and summarizing newsletters using DeepSeek Flash."""

import logging

from pydantic import BaseModel, Field

from core.config import AUTO_GO_MODEL
from core.llm import clients

logger = logging.getLogger("engine")

PREFILTER_CHAR_CAP = 12000
MAX_BATCH_CHARS = 60000
PREFILTER_PROMPT_PREFIX = "Here is the batch of newsletters to summarize:\n"


class NewsletterTriageItem(BaseModel):
    """Structured triage details for a single newsletter."""

    source_id: str = Field(description="The source_id of the newsletter snapshot")
    summary: str = Field(description="A concise 1-2 sentence summary of key tickers, companies, topics, and catalysts.")


class NewsletterTriageResponse(BaseModel):
    """Aggregated triage response for a batch of newsletters."""

    summaries: list[NewsletterTriageItem]


async def summarize_newsletters(chunks: list[dict], *, max_batch_chars: int = MAX_BATCH_CHARS) -> dict[str, str]:
    """Generates concise 1-2 sentence summaries for a batch of newsletters.

    Args:
        chunks: List of newsletter chunk dictionaries containing 'source_id',
            'content', 'sender', 'subject'.
        max_batch_chars: Approximate prompt character budget per model call.

    Returns:
        A dictionary mapping source_id to its concise summary string.
        Returns an empty dict if the LLM call fails.
    """
    if not chunks:
        return {}

    area_batches = list(_split_batches(chunks, max_batch_chars=max_batch_chars))
    logger.info(f"Pre-filtering {len(chunks)} newsletters using {AUTO_GO_MODEL} in {len(area_batches)} batch(es)...")

    system_prompt = (
        "You are an expert financial research assistant. Your task is to review a batch of raw ingested financial newsletters "
        "and produce a concise 1-2 sentence summary of the key tickers, companies, macroeconomic events, and potential catalysts "
        "mentioned in each newsletter.\n\n"
        "Be extremely objective and factual. Strip out all marketing fluff, advertisements, affiliate links, and generic commentary. "
        "Focus only on material market-moving signals. Provide the exact source_id associated with each summary."
    )

    client = clients.get_auto_go_client(purpose="newsletter-pre-filter")
    summary_map: dict[str, str] = {}
    batch_limit = max(0, max_batch_chars - len(PREFILTER_PROMPT_PREFIX))

    try:
        for batch in area_batches:
            try:
                user_prompt = PREFILTER_PROMPT_PREFIX + _format_batch(batch, max_chars=batch_limit)
                resp = await client.chat.completions.create(
                    model=AUTO_GO_MODEL,
                    response_model=NewsletterTriageResponse,
                    messages=[
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    max_retries=2,
                )
                for item in resp.summaries:
                    summary_map[item.source_id] = item.summary
            except Exception:
                logger.exception("Pre-filtering batch of %d newsletters failed; keeping prior summaries", len(batch))
        logger.info(f"Successfully generated summaries for {len(summary_map)} newsletters.")
        return summary_map
    finally:
        await clients.close_client(client, "auto_go")


def _split_batches(chunks: list[dict], *, max_batch_chars: int) -> list[list[dict]]:
    """Group chunks so one prompt call stays within the aggregate character budget."""
    batches: list[list[dict]] = []
    batch: list[dict] = []
    batch_chars = 0
    batch_limit = max(0, max_batch_chars - len(PREFILTER_PROMPT_PREFIX))
    for chunk in chunks:
        size = len(_format_batch([chunk], max_chars=batch_limit)) + 8
        if batch and batch_chars + size > batch_limit:
            batches.append(batch)
            batch = []
            batch_chars = 0
        batch.append(chunk)
        batch_chars += size
    if batch:
        batches.append(batch)
    return batches


def _format_batch(chunks: list[dict], *, max_chars: int | None = None) -> str:
    """Render one batch of newsletter chunks for the pre-filter prompt."""
    batch_str = ""
    for chunk in chunks:
        batch_str += (
            f"\n---\n"
            f"Source ID: {str(chunk.get('source_id', ''))[:200]}\n"
            f"Sender: {str(chunk.get('sender', 'Unknown'))[:200]}\n"
            f"Subject: {str(chunk.get('subject', 'No Subject'))[:300]}\n"
            f"Content: {str(chunk.get('content', ''))[:PREFILTER_CHAR_CAP]}\n"
            f"---\n"
        )
    if max_chars is not None and len(batch_str) > max_chars:
        return batch_str[:max_chars]
    return batch_str
