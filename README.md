# Govee Curtain GIF Studio

A mobile-first PWA that uses **Gemini + sandboxed Python/Pillow code generation** to create crisp, exact-resolution animated GIFs for **Govee Curtain Lights** (`H70B3` 20×26, `H70B1` 20×26, `H70BC` Pro 30×32) with a live glowing LED-curtain simulator preview and one-tap phone save/share.

## Why Python codegen instead of raw image models?
- **Exact 1:1 LED pixel art** (`20×26`) on pure `#000000` black (no blurry antialiasing or grey haze).
- **Arbitrary durations & smooth transitions** (e.g., 5 Christmas icons × 10 seconds each with clean fade-out / fade-in transitions) while staying well under Govee's GIF file-size limit.
- **Iterative refinement**: tweak colors, speeds, or icons with follow-up prompts.

## Environment Variables
| Variable | Default | Description |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | *(required)* | Google Gemini API key |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Gemini model to use |
| `DATA_DIR` | `/data` | Persistent directory for saved GIFs & scripts |
