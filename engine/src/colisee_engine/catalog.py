"""Données de référence du conseil. Modifiables : ce sont des estimations, pas des mesures.

- Bits par poids selon la quantization (GGUF / Ollama), poids moyens constatés.
- Catalogue de modèles Ollama courants pour les suggestions (état mi-2026 : vérifier sur
  https://ollama.com/library avant de télécharger, les étiquettes évoluent).
- GPU de référence pour « et si j'achetais… » : VRAM et bande passante mémoire constructeur.
"""

QUANT_BITS = {
    "Q2_K": 3.35, "Q3_K_S": 3.5, "Q3_K_M": 3.9, "Q3_K_L": 4.27, "IQ4_XS": 4.25, "Q4_0": 4.55,
    "Q4_1": 5.0, "Q4_K_S": 4.6, "Q4_K_M": 4.85, "MXFP4": 4.25, "Q5_0": 5.5, "Q5_K_S": 5.55,
    "Q5_K_M": 5.7, "Q6_K": 6.6, "Q8_0": 8.5, "F16": 16.0, "BF16": 16.0, "F32": 32.0,
}  # fmt: skip

# usage : code, resume, francais, outils, general. active_b : paramètres actifs (MoE).
CATALOGUE = [
    {"tag": "qwen2.5-coder:7b", "params_b": 7.6, "quant": "Q4_K_M", "usages": ["code"]},
    {"tag": "qwen2.5-coder:14b", "params_b": 14.8, "quant": "Q4_K_M", "usages": ["code"]},
    {"tag": "qwen3:8b", "params_b": 8.2, "quant": "Q4_K_M", "usages": ["general", "code", "outils", "francais"]},
    {"tag": "qwen3:14b", "params_b": 14.8, "quant": "Q4_K_M", "usages": ["general", "code", "outils", "francais"]},
    {"tag": "qwen3:30b-a3b", "params_b": 30.5, "active_b": 3.3, "quant": "Q4_K_M", "usages": ["general", "code", "outils"]},
    {"tag": "llama3.1:8b", "params_b": 8.0, "quant": "Q4_K_M", "usages": ["general", "outils", "resume"]},
    {"tag": "gemma3:4b", "params_b": 4.3, "quant": "Q4_K_M", "usages": ["general", "resume", "francais"]},
    {"tag": "gemma3:12b", "params_b": 12.2, "quant": "Q4_K_M", "usages": ["general", "resume", "francais"]},
    {"tag": "gemma3:27b", "params_b": 27.4, "quant": "Q4_K_M", "usages": ["general", "resume", "francais"]},
    {"tag": "mistral-nemo:12b", "params_b": 12.2, "quant": "Q4_0", "usages": ["general", "francais", "resume"]},
    {"tag": "mistral-small3.1:24b", "params_b": 24.0, "quant": "Q4_K_M", "usages": ["general", "francais", "outils"]},
    {"tag": "phi4:14b", "params_b": 14.7, "quant": "Q4_K_M", "usages": ["code", "general"]},
    {"tag": "granite3.3:8b", "params_b": 8.2, "quant": "Q4_K_M", "usages": ["outils", "general"]},
    {"tag": "deepseek-r1:8b", "params_b": 8.2, "quant": "Q4_K_M", "usages": ["code", "general"]},
]  # fmt: skip

# Bande passante mémoire constructeur (Go/s). Le débit de génération en dépend presque linéairement.
GPUS = [
    {"id": "arc-b580", "nom": "Intel Arc B580", "vram_go": 12, "bw_gbs": 456},
    {"id": "rtx-3060-12", "nom": "NVIDIA RTX 3060 12 Go", "vram_go": 12, "bw_gbs": 360},
    {"id": "rtx-4060ti-16", "nom": "NVIDIA RTX 4060 Ti 16 Go", "vram_go": 16, "bw_gbs": 288},
    {"id": "rtx-3090", "nom": "NVIDIA RTX 3090 (occasion)", "vram_go": 24, "bw_gbs": 936},
    {"id": "rx-7900xtx", "nom": "AMD RX 7900 XTX", "vram_go": 24, "bw_gbs": 960},
    {"id": "rtx-4090", "nom": "NVIDIA RTX 4090", "vram_go": 24, "bw_gbs": 1008},
    {"id": "rtx-5090", "nom": "NVIDIA RTX 5090", "vram_go": 32, "bw_gbs": 1792},
]

# Part de la bande passante réellement atteinte en génération (llama.cpp, mesures publiques usuelles).
GPU_EFFICIENCY = 0.6

USAGES = {
    "code": ("code", "le code"),
    "resume": ("summaries", "les résumés"),
    "francais": ("French", "le français"),
    "outils": ("tool calling", "l'appel d'outils"),
    "general": ("general use", "l'usage général"),
}
