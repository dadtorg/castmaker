# Notice

Required Notice: Copyright 2026 Castmaker

## License

Castmaker is free for noncommercial use under the PolyForm Noncommercial License 1.0.0, whose full
text is in [LICENSE.md](LICENSE.md). That license permits personal use, research, hobby projects,
education, and use by charitable, public research and government organizations, and it lets you
change and share the software for those purposes.

Any commercial use needs a separate license, and that includes a commercial fork or a product built
on Castmaker. To ask for one, open an issue in this repository titled "Commercial license" and
describe the intended use.

## Third-party software

The renderer image that Castmaker rents (`castden/comfyui` on Docker Hub) contains software from
other projects, each under its own license and shipped with its own source:

| Component | License |
|---|---|
| ComfyUI | GPL-3.0 |
| ComfyUI-KJNodes | GPL-3.0 |
| ComfyUI-Login | MIT |
| ComfyUI-Krea2-Ostris-Edit | MIT |

Castmaker talks to ComfyUI over its HTTP interface and includes none of its code.

The Python and JavaScript libraries Castmaker depends on keep their own licenses. `requirements.lock`
and `web/package-lock.json` pin them.

## Models

Castmaker downloads model files from their publishers when you install it, so this repository and
its images contain no model weights. Each model is governed by its publisher's terms, which you
accept when you download it:

| Model | Source | Terms |
|---|---|---|
| Krea 2 (diffusion model, text encoder, VAE) | Hugging Face, `Comfy-Org/Krea-2` | Krea 2 Community License |
| `krea2_darkbrush` | CivitAI model 2726235 | the terms on its CivitAI page |
| RPG v7 | CivitAI model 2968531 | the terms on its CivitAI page |
