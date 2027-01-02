"""Shared paths, endpoints, constants and visual settings."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CACHE = ROOT / ".cache"

URL_EDITION = "https://quelleia.com/donnees/edition.json"
URL_MODELSDEV = "https://models.dev/api.json"
URL_OPENROUTER_MODELS = "https://openrouter.ai/api/v1/models"
URL_OPENROUTER_ENDPOINTS = (
    "https://openrouter.ai/api/v1/models/{id}/endpoints"
)

DEFAULT_RATE_EUR_PER_USD = 0.93605648
CACHE_MAX_AGE = 24 * 3600.0

# Inputs (formerly CLI parameters; the CLI takes no parameters now).
CSV_PATH = ROOT / "modeles.csv"
OUTPUT_SVG = ROOT / "pareto.svg"
OUTPUT_HTML = ROOT / "index.html"
OPENROUTER_MATCHES_PATH = ROOT / "openrouter_matches.json"
QUELLEIA_STATUSES = ["classé", "provisoire"]
PRICE_MIX = "7:2:1"  # cache read : input : output
Y_MIN = 45.0
FIGSIZE = (50, 15)
PNG_WIDTH = 5000
REFRESH_REMOTE_DATA = False
PROMPT_FOR_UNMATCHED_MODELS = True
VERBOSE = False

# Chart palette
BLACK = "#0d0d0d"
GREY = "#6b7280"
GRID = "#e6e6e6"
BLUE = "#2563eb"
BLUE_EDGE = "#ffffff"
YELLOW = "#f9e79f"
GOLD = "#d4a017"

# Reliability thresholds (QuelleIA coverage is a percentage).
COUV_MIN = 20.0
COUV_DOUTE = 80.0
MARGE_DOUTE = 8.0
CAP_EXTENSION = 20.0

# Same-price grouping threshold for bracket annotations on Pareto charts.
PRICE_GROUP_RATIO = 1.05

# QuelleIA editor -> official provider id(s) in models.dev.
OFFICIAL_PROVIDERS = {
    "OpenAI": ["openai"],
    "Anthropic": ["anthropic"],
    "Google DeepMind": ["google"],
    "DeepSeek": ["deepseek"],
    "Meta AI": ["meta"],
    "Xiaomi": ["xiaomi"],
    "MiniMax": ["minimax"],
    "Alibaba": ["alibaba"],
    "Thinking Machines": ["thinkingmachines"],
    "xAI": ["xai"],
    "Mistral AI": ["mistral"],
    "Z.ai (Zhipu AI)": ["zai", "zhipuai"],
    "Moonshot": ["moonshotai"],
    "Cohere": ["cohere"],
}

# Effort ranking used for the two QuelleIA charts: highest explicit effort
# available with a finite AA cost. Unqualified / Persistent versions are ignored
# when an explicit effort version exists.
GLOBAL_EFFORT_RANK = {
    "presistent": 17,
    "max": 16,
    "xhigh": 15,
    "high": 14,
    "medium": 13,
    "low": 12,
    "minimal": 11,
    "reasoning": 10,
}

# Canonical lowercase effort labels.
EFFORT_ALIASES = {
    "low": "low",
    "medium": "medium",
    "high": "high",
    "xhigh": "xhigh",
    "x-high": "xhigh",
    "max": "max",
    "minimal": "minimal",
    "instant": "instant",
    "reasoning": "reasoning",
    "thinking": "reasoning",
    "non-reasoning": "non-reasoning",
    "non-thinking": "non-reasoning",
}

NON_REASONING_EFFORTS = {"non-reasoning", "minimal", "instant"}

# Estimated-score marker (pareto.estimated chart only).
ESTIMATED_MARKER = "D"
ESTIMATED_MARKER_SIZE = 60

MONTHS_EN = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]