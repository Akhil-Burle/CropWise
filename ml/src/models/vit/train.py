"""Fine-tune ImageNet-pretrained ViT-B/16 on the same manifests as the CNN.

Uses the shared training engine, selecting checkpoints by validation macro F1.
Run python ml/run_vit.py for setup, or this script --help for training options.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from src.models.cnn.train import main

if __name__ == "__main__":
    main(family="vit")
