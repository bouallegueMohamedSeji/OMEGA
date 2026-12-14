# Resource admission

The scheduler reads NVIDIA free VRAM and utilization, Windows free RAM and available commit, Blender and FFmpeg process presence, and the count of resident Ollama models. It does not request model content. Missing data blocks heavy work. Existing residency or renderer presence conservatively blocks launch even if compute is low.

The provisional thresholds in [resources.toml](../config/resources.toml) use MiB. Qwen4 requires at least 23,757 MiB free RAM, 15,565 MiB free VRAM and 24,576 MiB commit. The earlier successful council review informed RAM and GPU cutoffs. Commit and other models' thresholds are engineering estimates, pending controlled measurement.

A dispatcher mutex and a database lease serialize managed work. Check before claim and after containment before launch. Recheck approximately every two seconds during local inference. Severe pressure or an external renderer stops owned work. Polling cannot guarantee zero overlap with an external process. The Ollama client can be stopped, but an independently running server might continue processing. Such outcomes are uncertain.

Never call the old eviction helpers, unload another workflow's model, disable a watchdog or change GPU settings as part of normal dispatch. Ollama is opt-in. Standalone llama.cpp uses the existing weight files without installing, converting or replacing them.
