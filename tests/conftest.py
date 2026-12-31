import sys
from pathlib import Path

# Os scripts do pipeline importam `fontes` e `grafia` pelo nome, como quando
# rodam com `uv run python src/...`; os testes precisam do mesmo caminho.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
