# Priority retry and paired laptop telemetry · 0.3.2.2 preview

Use Check saved reference on a failed image job. Confirm the image. With priority enabled on a local Qwen and Shapecast host, select Free local Qwen VRAM only if Ollama is dedicated to this workspace. Queueing authorizes the memory action before generation review. The worker checks its lease and the scheduler drains local work. Ollama's resident model list cannot establish whether an outside app is using it.

A queued retry can request one unload of qwen3:4b on loopback when it is the only loaded model and uses GPU memory. No model input, image or prompt is sent to Ollama. The next measurement determines eligibility. No external processes are suspended. Cancelling or finishing releases the scheduling hold once no other priority work needs the GPU. Qwen loads on demand. Unknown jobs keep their reservations. The retry needs a separate exact request approval.

With zero Ollama GPU usage, check other applications on the GPU host. A reported shortfall is for the admission threshold only. Meeting it does not guarantee that inference will fit.

Laptop GPU memory is optional and informational. The worker samples a single NVIDIA GPU with nvidia-smi. Worker memory never counts toward another device's budget. A stale report is hidden after 15 seconds. If there is no heartbeat, check laptop power, Tailscale and the worker window. Resume sharing with the saved pairing. An offline worker must reconnect to learn about the update. Keep credentials private.
