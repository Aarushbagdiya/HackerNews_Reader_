"""
HN Thread Intelligence Tool
Usage: python main.py "<your query>"
Demo:  python main.py "SQLite in production"
"""
import sys
from fetcher import collect_data
from chunker import build_thread_chunks
from digest import generate_digest


def main():
    if sys.stdout.encoding != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8')
    query = sys.argv[1] if len(sys.argv) > 1 else "SQLite in production"

    print(f"\n🔍 Query: {query}\n{'─'*50}", flush=True)

    # Stage 1: Fetch
    comments, audit = collect_data(query)
    print_audit(audit)

    # Stage 2: Chunk
    chunks = build_thread_chunks(comments)

    # Stage 3: Digest
    digest = generate_digest(query, chunks)

    # Output
    print("\n" + digest, flush=True)
    save_digest(query, digest, audit)


def print_audit(audit: dict):
    print(f"\n📊 Data Audit", flush=True)
    print(f"  Stories fetched   : {audit['stories_fetched']}", flush=True)
    print(f"  Raw comments      : {audit['raw_comments']}", flush=True)
    print(f"  Comments kept     : {audit['kept_comments']}", flush=True)
    print(f"  Comments discarded: {audit['thrown_away']}", flush=True)
    for reason, count in audit['reasons'].items():
        print(f"    ↳ {reason}: {count}", flush=True)


def save_digest(query: str, digest: str, audit: dict):
    filename = query.lower().replace(" ", "_")[:40] + "_digest.txt"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(f"Query: {query}\n\n")
        f.write("=== DATA AUDIT ===\n")
        for k, v in audit.items():
            f.write(f"{k}: {v}\n")
        f.write("\n=== DIGEST ===\n\n")
        f.write(digest)
    print(f"\n💾 Saved to: {filename}", flush=True)


if __name__ == "__main__":
    main()
