import os

# LifeDesk AI Engine is strictly local-first and CPU-bound for embeddings and OCR.
# Enable offline mode for HuggingFace before any dependencies are imported.
os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["TRANSFORMERS_OFFLINE"] = "1"
