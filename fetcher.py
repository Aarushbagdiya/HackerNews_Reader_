"""
Stage 1: Data Acquisition & Audit
Fetches stories and comments from the live Hacker News APIs.
"""
import re
import os
import json
import requests
import concurrent.futures


ALGOLIA_SEARCH_URL = "https://hn.algolia.com/api/v1/search"
FIREBASE_ITEM_URL = "https://hacker-news.firebaseio.com/v0/item/{id}.json"

session = requests.Session()


# Words that add noise to search queries without helping find related discussions
_STOP_WORDS = {
    "in", "the", "a", "an", "of", "for", "to", "and", "or", "is", "it",
    "on", "with", "vs", "how", "why", "what", "when", "my", "your", "best",
    "using", "about", "does", "should", "can", "do", "use", "be", "at",
}

SAMBANOVA_API_KEY = os.getenv("SAMBANOVA_API_KEY", "eb41a757-7daf-4ae3-a127-aad555fbe199")


def _algolia_search(query: str, count: int) -> list[dict]:
    """Raw Algolia search, returns hit dicts with id, title, and num_comments."""
    resp = session.get(ALGOLIA_SEARCH_URL, params={
        "query": query,
        "tags": "story",
        "hitsPerPage": count,
    }, timeout=10)
    resp.raise_for_status()
    hits = resp.json().get("hits", [])
    return [{
        "id": int(h["objectID"]),
        "title": h["title"],
        "num_comments": h.get("num_comments", 0),
        "points": h.get("points", 0),
        "url": h.get("url", ""),
    } for h in hits]


def search_stories(query: str, n: int = 5) -> list[dict]:
    """
    Fetch top n stories using broadened relevance search.
    Does multiple passes to catch related discussions even when
    titles don't contain the exact query words.
    Results are deduplicated, then filtered by an LLM for technical relevance.
    """
    seen_ids = set()
    candidates = []

    def _collect(q, count):
        for hit in _algolia_search(q, count):
            if hit["id"] not in seen_ids:
                seen_ids.add(hit["id"])
                candidates.append(hit)

    # Pass 1: Full query, grab extra candidates for better selection
    _collect(query, count=20)

    # Pass 2: Key terms only — removes filler words so Algolia matches more broadly
    key_terms = [w for w in query.lower().split() if w not in _STOP_WORDS and len(w) > 1]
    if key_terms and len(key_terms) < len(query.split()):
        _collect(" ".join(key_terms), count=10)

    if not candidates:
        return []

    # Rank by popularity (points + comments weight)
    candidates.sort(key=lambda s: s["points"] * 1.5 + s["num_comments"], reverse=True)
    
    # Prune to top 12 for the LLM filter
    top_candidates = candidates[:12]
    
    print(f'[search] evaluating {len(top_candidates)} stories for technical relevance to "{query}"...', flush=True)
    
    technical_ids = filter_technical_stories(query, top_candidates)
    
    # Filter and sort our original candidate list based on the AI's selection
    result = [s for s in top_candidates if s["id"] in technical_ids]
    
    # If AI filter failed or was too strict, fall back to weighted ranking
    if not result:
        return top_candidates[:n]
        
    return result[:n]


def filter_technical_stories(query: str, stories: list[dict]) -> list[int]:
    """
    Uses SambaNova to select the story IDs that are most technically relevant to the query.
    Helps ignore anecdotal or off-topic popular stories.
    """
    story_list_str = "\n".join([f"- ID: {s['id']} | Title: {s['title']}" for s in stories])
    
    system_prompt = (
        "You are a technical curator. Your task is to select the IDs of stories that are "
        "technically relevant to the user's query. Ignore personal anecdotes, jokes, or off-topic memes "
        "unless they contain significant technical discussion. "
        "Respond ONLY with a JSON list of IDs, e.g., [123, 456]."
    )
    user_prompt = f"User Query: {query}\n\nCandidate Stories:\n{story_list_str}"

    try:
        from openai import OpenAI
        client = OpenAI(base_url="https://api.sambanova.ai/v1", api_key=SAMBANOVA_API_KEY)
        
        response = client.chat.completions.create(
            model="Meta-Llama-3.3-70B-Instruct",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            temperature=0.0 # High precision
        )
        content = response.choices[0].message.content.strip()
        # Extract JSON list if the model wrapped it in backticks
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].strip()
            
        return json.loads(content)
    except Exception as e:
        print(f"[warning] story relevance filter failed: {e}. Falling back to default ranking.", flush=True)
        return [s["id"] for s in stories]


def fetch_item(item_id: int) -> dict | None:
    """Fetch a single story or comment by ID from the Firebase API."""
    resp = session.get(FIREBASE_ITEM_URL.format(id=item_id), timeout=10)
    resp.raise_for_status()
    data = resp.json()
    return data  # Returns None naturally if the API returns null


def _clean_html(text: str) -> str:
    """Strip HTML tags from a comment's text field."""
    return re.sub(r'<[^>]+>', '', text)


def fetch_comment_tree(story: dict, max_depth: int = 3) -> list[dict]:
    """
    Recursively fetch all comments for a story up to max_depth levels.
    Fetches items concurrently level-by-level to vastly improve execution timing.
    Returns a flat list of comment dicts, each annotated with:
      - 'depth': int (0 = top-level reply to story, 1 = reply to reply, etc.)
      - 'story_id': int
      - 'story_title': str
    """
    flat_comments = []

    def _fetch_concurrently(item_ids):
        # Using ThreadPoolExecutor reduces network I/O wait significantly
        with concurrent.futures.ThreadPoolExecutor(max_workers=25) as executor:
            return list(executor.map(fetch_item, item_ids))

    story_item = fetch_item(story["id"])
    if not story_item or not story_item.get("kids"):
        return flat_comments

    current_level_ids = story_item.get("kids", [])

    for current_depth in range(max_depth + 1):
        if not current_level_ids:
            break

        items = _fetch_concurrently(current_level_ids)
        next_level_ids = []

        for item in items:
            if item is None:
                continue
            item["depth"] = current_depth
            item["story_id"] = story["id"]
            item["story_title"] = story["title"]
            flat_comments.append(item)

            if item.get("kids"):
                next_level_ids.extend(item["kids"])

        current_level_ids = next_level_ids

    return flat_comments


def _apply_filters(comments: list[dict]) -> tuple[list[dict], dict]:
    """
    Apply all data quality filters. Returns (kept_comments, reasons_dict).
    Each filter is documented inline.
    """
    reasons = {
        "deleted_or_dead": 0,
        "empty_text": 0,
        "too_short (<20 chars)": 0,
    }
    kept = []

    for c in comments:
        # Rule 1: Drop deleted or dead comments
        if c.get("deleted") or c.get("dead"):
            reasons["deleted_or_dead"] += 1
            continue

        raw_text = c.get("text") or ""
        cleaned = _clean_html(raw_text).strip()

        # Rule 2: Drop comments with no text after stripping HTML
        if not cleaned:
            reasons["empty_text"] += 1
            continue

        # Rule 3: Drop very short comments (noise like "+1", "lol", "agreed")
        if len(cleaned) < 20:
            reasons["too_short (<20 chars)"] += 1
            continue

        # Attach cleaned text for downstream stages
        c["cleaned_text"] = cleaned
        kept.append(c)

    return kept, reasons


def collect_data(query: str) -> tuple[list[dict], dict]:
    """
    Orchestrates the full data pull for a query.
    Returns:
      - comments: list of all collected comment dicts
      - audit: dict with stats (stories_fetched, raw_comments, kept_comments, thrown_away, reasons)
    """
    stories = search_stories(query, n=5)

    all_comments = []
    for story in stories:
        print(f'[fetching] "{story["title"]}" (id={story["id"]})...', flush=True)
        tree = fetch_comment_tree(story, max_depth=3)
        all_comments.extend(tree)

    raw_count = len(all_comments)
    kept, reasons = _apply_filters(all_comments)

    audit = {
        "stories_fetched": len(stories),
        "raw_comments": raw_count,
        "kept_comments": len(kept),
        "thrown_away": raw_count - len(kept),
        "reasons": reasons,
    }

    return kept, audit
