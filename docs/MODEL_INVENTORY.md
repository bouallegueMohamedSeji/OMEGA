# Observed installed models

Ollama 0.40.21 API inventory and v2 manifests on 14 December 2026. Sizes include manifest layers and may count shared content more than once.

| Tag | Manifest prefix | GiB | Format | Route |
|---|---|---:|---|---|
| gemma4-26b-a4b-qat:latest | 98cf063e71a2 | 13.45 | Q4_0 | gemma |
| gpt-oss:20b | f38aa0c53da5 | 12.85 | MXFP4 | gpt |
| qwen3:30b | ad815644918f | 17.28 | Q4_K_M | qwen3 |
| qwen4-35b-a3b-128k:latest | 90156fda7213 | 34.44 | Q4_K_M | qwen4 |
| qwen3guard:latest | f2671b21210c | 0.75 | Q8_0 | inventory only |
| nomic-embed-text:latest | 0a109f422b47 | 0.26 | F16 | inventory only |
| bugtraceai-apex-hermes:latest | 9d56778d5b3d | 15.64 | Q4_K_M | excluded |
| hf.co/BugTraceAI/BugTraceAI-Apex-G4-26B-Q4:latest | cbb8a163c830 | 15.64 | Q4_K_M | excluded |

The two excluded tags share a weight layer. No deletion or renaming is recommended. The custom Qwen4 reports 56.4B stored parameters and a 35B-A3B label. Its installed Ollama parameters request four draft tokens. Standalone CLI generation does not assume identical parameters.

Weight presence checks use manifest digest prefix, expected tag and byte length. Full multi-gigabyte weight hashes are not recomputed each dispatch. A changed prefix requires review. Refresh with `models --refresh`.
