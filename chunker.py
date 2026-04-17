"""
Stage 2: Chunking & Structure
Transforms a flat list of comments into thread-based chunks for LLM consumption.

Thread-based chunking preserves the reply-chain structure (who is responding to whom),
keeps the most semantically cohesive unit of HN discourse together, and produces chunks
of predictable, bounded size. Depth metadata lets the digest generator weight top-level
takes more heavily than deep sub-replies.
"""

MAX_CHUNK_CHARS = 4000  # ~1000 tokens, safe margin for Llama 3 / SambaNova context


def _format_comment(comment: dict) -> str:
    """Format a single comment with depth indentation and metadata."""
    depth = comment.get("depth", 0)
    score = comment.get("score", 0)
    text = comment.get("cleaned_text", "")
    indent = "  " * depth
    return f"{indent}[depth-{depth}] (score: {score}) {text}"


def build_thread_chunks(comments: list[dict]) -> list[str]:
    """
    Groups comments by their top-level parent (depth=0 comment).
    Each chunk is a formatted string representing one full thread.

    Format for each comment within a chunk:
      [depth-{depth}] (score: {points}) {cleaned_text}

    Indent each depth level with 2 spaces * depth for readability.

    If a single thread chunk exceeds MAX_CHUNK_CHARS, truncate at the last
    complete comment boundary before the limit (never mid-comment).
    """
    # Step 1: Group comments by story, then by top-level thread.
    # We walk the flat list in order and start a new thread every time depth==0.
    threads = []  # Each entry: {"story_title": str, "comments": [comment, ...]}
    current_thread = None

    for c in comments:
        if c["depth"] == 0:
            # Start a new thread
            if current_thread is not None:
                threads.append(current_thread)
            current_thread = {
                "story_title": c.get("story_title", "Unknown"),
                "comments": [c],
            }
        else:
            # Attach to the current thread (replies follow their parent in the flat list)
            if current_thread is not None:
                current_thread["comments"].append(c)

    # Don't forget the last thread
    if current_thread is not None:
        threads.append(current_thread)

    # Step 2: Format each thread into a chunk string
    chunks = []
    for thread in threads:
        header = f'=== Thread from story: "{thread["story_title"]}" ==='
        lines = [header]
        current_size = len(header)

        for comment in thread["comments"]:
            formatted = _format_comment(comment)
            # Truncate at last complete comment boundary if chunk would exceed limit
            if current_size + len(formatted) + 1 > MAX_CHUNK_CHARS:
                break
            lines.append(formatted)
            current_size += len(formatted) + 1  # +1 for the newline

        chunks.append("\n".join(lines))

    story_count = len(set(c.get("story_title", "") for c in comments))
    print(f"[chunker] {len(chunks)} thread chunks across {story_count} stories", flush=True)

    return chunks
