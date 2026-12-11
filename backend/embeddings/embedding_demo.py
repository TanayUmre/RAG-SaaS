import os
from math import hypot
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv(Path(__file__).resolve().parents[2] / ".env")

api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
if not api_key:
    raise SystemExit("Set GEMINI_API_KEY in the project root .env file.")

sentences = [
    "How do I reset my password?",
    "I forgot my login credentials.",
    "How do I bake sourdough?",
]
with genai.Client(api_key=api_key) as client:
    result = client.models.embed_content(
        model="gemini-embedding-001",
        contents=[types.Content(parts=[types.Part(text=sentence)]) for sentence in sentences],
        config={"task_type": "SEMANTIC_SIMILARITY"},
    )
vectors = [embedding.values or [] for embedding in result.embeddings or []]
if len(vectors) != len(sentences) or any(not hypot(*vector) for vector in vectors):
    raise SystemExit("Gemini did not return valid sentence embeddings.")
query, *candidates = vectors
for sentence, vector in zip(sentences[1:], candidates):
    dot_product = sum(a * b for a, b in zip(query, vector))
    score = dot_product / (hypot(*query) * hypot(*vector))
    print(f"{score:.3f}  {sentence}")
