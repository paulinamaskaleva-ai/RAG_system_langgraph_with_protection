"""Настройки читаются из .env рядом с app.py, а не из случайной рабочей папки."""
import os
import json
from dataclasses import dataclass, field
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENV_PATH = ROOT / '.env'
load_dotenv(ENV_PATH, override=True, encoding='utf-8-sig')
SOURCES = ('habr', 'science', 'news')
DATASET_PROFILES = json.loads((ROOT/'configs/datasets.json').read_text(encoding='utf-8'))

def get_datasets(profile='lab4_light'):
    if profile not in DATASET_PROFILES:
        raise ValueError('Неизвестный профиль корпусов: '+profile)
    return DATASET_PROFILES[profile]['datasets'].copy()

DATASETS = get_datasets()

def env_int(name, default):
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        raise ValueError(f'{name}: требуется целое число') from None

@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.getenv('DATA_DIR', str(ROOT / 'data/index'))))
    index_mode: str = field(default_factory=lambda: os.getenv('INDEX_MODE', 'sparse'))
    embedding_model: str = field(default_factory=lambda: os.getenv('EMBEDDING_MODEL', 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'))
    retrieval_retries: int = field(default_factory=lambda: env_int('MAX_RETRIEVAL_RETRIES', 1))
    generation_retries: int = field(default_factory=lambda: env_int('MAX_GENERATION_RETRIES', 1))
    chunk_size: int = field(default_factory=lambda: env_int('CHUNK_SIZE', 1000))
    chunk_overlap: int = field(default_factory=lambda: env_int('CHUNK_OVERLAP', 150))
    chunk_strategy: str = field(default_factory=lambda: os.getenv('CHUNK_STRATEGY', 'sentence'))
    context_chars: int = field(default_factory=lambda: env_int('CONTEXT_CHARS', 6500))

    def __post_init__(self):
        self.data_dir = Path(self.data_dir)
        if not self.data_dir.is_absolute():
            self.data_dir = ROOT / self.data_dir
        if self.index_mode not in ('sparse', 'semantic'):
            raise ValueError('INDEX_MODE: выберите sparse или semantic')
        if not 0 <= self.retrieval_retries <= 3 or not 0 <= self.generation_retries <= 2:
            raise ValueError('MAX_RETRIEVAL_RETRIES: 0–3; MAX_GENERATION_RETRIES: 0–2')
        if not 200 <= self.chunk_size <= 4000 or not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError('CHUNK_SIZE: 200–4000; CHUNK_OVERLAP должен быть меньше CHUNK_SIZE')
        if self.chunk_strategy not in ('fixed', 'sentence'):
            raise ValueError('CHUNK_STRATEGY: fixed или sentence')
        if not 1000 <= self.context_chars <= 15000:
            raise ValueError('CONTEXT_CHARS: 1000–15000')
