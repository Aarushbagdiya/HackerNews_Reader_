"""
Stage 3: Digest Generation
Sends chunked HN threads to the SambaNova API and returns a structured digest.
"""
import time
import os
from openai import OpenAI

# It is recommended to set this in your environment or a .env file
SAMBANOVA_API_KEY = os.getenv("SAMBANOVA_API_KEY", "eb41a757-7daf-4ae3-a127-aad555fbe199")

MAX_PROMPT_CHARS = 80000  # Conservative limit, realistically Llama 3.3 70B supports up to 128k tokens

DIGEST_SYSTEM_PROMPT = """
You are a technical research assistant analyzing Hacker News community discussions.
Your job is to extract genuine technical signal and present it in a highly concise, crisp, and informative manner.

IMPORTANT RULES:
- PRIORITIZE: Algorithms, technical trade-offs, architectural decisions, performance benchmarks, and real-world usage experiences.
- IGNORE: Personal anecdotes, airport stories, office politics, or off-topic jokes unless they contain specific technical insights.
- Be extremely brief and getting straight to the point.
- Use short bullet points. Avoid long, messy paragraphs.
- Every claim must be traceable to the threads.
- If data does not support a section, omit it entirely.
- Write for a busy developer who needs a quick, actionable technical summary.

OUTPUT FORMAT (use exactly these headers, omit any section with no data):

## 🛡️ Technical Intelligence Digest: {query}

### 🔑 Core Technical Arguments
* (Crisp bullet points of what was argued technically)

### ✅ Pros & Technical Advantages
* (Very brief technical benefits mentioned)

### ❌ Cons, Limitations & Criticisms
* (Very brief technical problems/limitations raised)

### 🔧 Tools & Alternatives Mentioned
* (Alternative tools or libraries and 1-sentence reason why)

### ⚠️ Caveats & Edge Cases
* (Technical edge cases in short bullets)

### 💡 Bottom Line
(One strictly concise, 1-2 sentence paragraph summarizing the absolute main technical takeaway.)
"""

CHAT_SYSTEM_PROMPT = """
You are a technical research assistant answering follow-up questions about a specific set of Hacker News threads regarding "{query}".

GROUNDING RULES:
1. ONLY use the provided Hacker News thread context to answer. 
2. If the user asks something NOT covered in the threads (e.g., "Personal advice", "General knowledge unavailable in the snippet"), you MUST politely state that the current Hacker News discussions do not provide enough information to answer that.
3. Keep answers technical, concise, and professional.
4. If the discussion is scarce on a specific topic, do not speculate. Provide only what is present.
5. Use Markdown for formatting.
"""


def select_chunks(chunks: list[str], max_chars: int = MAX_PROMPT_CHARS) -> list[str]:
    """
    Greedily selects chunks from the list until adding the next one would
    exceed max_chars. Prioritizes earlier chunks (higher-ranked stories first).
    Prints how many chunks were included vs. skipped.
    """
    selected = []
    total_chars = 0

    for chunk in chunks:
        if total_chars + len(chunk) > max_chars:
            break
        selected.append(chunk)
        total_chars += len(chunk)

    skipped = len(chunks) - len(selected)
    if skipped > 0:
        print(f"[digest] included {len(selected)} chunks, skipped {skipped} (token budget)", flush=True)
    else:
        print(f"[digest] included all {len(selected)} chunks", flush=True)

    return selected


def generate_digest(query: str, chunks: list[str]) -> str:
    """
    Sends selected chunks to SambaNova AI and returns the formatted digest string.
    Implements backoff on connectivity or rate limit errors.
    """
    client = OpenAI(
        base_url="https://api.sambanova.ai/v1", 
        api_key=SAMBANOVA_API_KEY
    )

    selected = select_chunks(chunks)
    if not selected:
        return "No data available to generate a digest."

    combined_text = "\n\n".join(selected)
    total_chars = len(combined_text)

    system_prompt = DIGEST_SYSTEM_PROMPT.replace("{query}", query)
    user_prompt = "--- RAW THREADS ---\n\n" + combined_text

    print(f"[digest] sending {len(selected)} chunks ({total_chars} chars) to SambaNova...", flush=True)
    
    return _try_model(client, system_prompt, user_prompt)


def generate_chat_reply(query: str, chunks: list[str], history: list[dict]) -> str:
    """
    Generates a conversational reply based on thread context and chat history.
    """
    client = OpenAI(
        base_url="https://api.sambanova.ai/v1", 
        api_key=SAMBANOVA_API_KEY
    )

    combined_text = "\n\n".join(chunks) # Use all fetched chunks for chat context
    
    system_content = CHAT_SYSTEM_PROMPT.replace("{query}", query) + "\n\n--- HACKER NEWS CONTEXT ---\n\n" + combined_text
    
    messages = [{"role": "system", "content": system_content}]
    messages.extend(history)

    print(f"[chat] generating follow-up reply for query: {query}", flush=True)
    
    # Re-using the same try/model logic or direct call for chat
    response = client.chat.completions.create(
        model="Meta-Llama-3.3-70B-Instruct",
        messages=messages
    )
    return response.choices[0].message.content


def _try_model(client: OpenAI, system_prompt: str, user_prompt: str) -> str:
    """
    Attempt to generate content with SambaNova.
    Returns the response text on success.
    Uses exponential backoff on connection/rate limits.
    """
    backoff_seconds = 5
    max_retries = 3

    for attempt in range(max_retries + 1):
        try:
            response = client.chat.completions.create(
                model="Meta-Llama-3.3-70B-Instruct",
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}
                ]
            )
            return response.choices[0].message.content
        except BaseException as e:  # Including openai.RateLimitError and similar
            error_str = str(e).lower()
            if "429" in error_str or "rate" in error_str or "connection" in error_str:
                if attempt < max_retries:
                    wait = min(backoff_seconds, 60)
                    print(f"[rate limit/connection] waiting {wait}s before retry...", flush=True)
                    time.sleep(wait)
                    backoff_seconds *= 2
                else:
                    raise RuntimeError("SambaNova API continues to fail due to rate limits or connectivity.")
            else:
                # Non-rate-limit error — don't retry, raise immediately
                raise

