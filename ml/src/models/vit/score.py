"""Score ViT checkpoints using the same scorer and latency method as the CNN."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.models.cnn.score import main

if __name__ == "__main__":
    main()
