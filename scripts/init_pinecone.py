"""Create the Pinecone index once (serverless, integrated embeddings).

Run from the project root:
    python -m scripts.init_pinecone
"""

from app.clients.pinecone import ensure_index, get_pinecone
from app.core.config import get_settings


def main() -> None:
    settings = get_settings()
    name = settings.pinecone_index
    print(f"Checking Pinecone index '{name}'...")
    created = ensure_index(settings)
    print("Created." if created else "Already exists.")

    desc = get_pinecone().describe_index(name)
    print(f"  host:   {desc.host}")
    print(f"  status: {desc.status}")
    print(f"  embed:  {desc.embed}")


if __name__ == "__main__":
    main()
