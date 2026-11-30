# Click & Collect — Automated Pakistan Product-to-Social Campaign

The pipeline is scheduled and chained. You do not need to manually start each GitHub Actions workflow.

## Automatic schedule and handoffs

1. **Every other day at 2:00 PM Pakistan time**, Product Discovery runs automatically. GitHub schedules a daily check at 09:00 UTC; a Pakistan-time date guard allows every second day, anchored on 26 November 2026.
2. When Product Discovery succeeds, **Campaign Assets starts automatically**. It verifies the public Markaz Pakistan Shop listing, downloads original photos, researches the market, creates three AI image concepts, generates one 10–15 second video prompt, writes SEO and four platform-specific captions, and uploads the images to Cloudinary.
3. The process pauses for your one manual creative task: copy the generated video prompt into your chosen video generator, create the video, and upload it at the upload page:
   https://muhammadayanproff-lab.github.io/free-ai-agent-workflow/upload-video.html
4. A background GitHub workflow checks the Cloudinary video folder every five minutes. When it detects a video uploaded after the latest campaign, it creates a final approval issue and attaches a combined review artifact. You do not need to copy a URL or run another workflow.
5. Review the original supplier image, AI concepts, video, SEO and captions. Also verify current product stock, final price and COD/payment availability at checkout. When ready, comment exactly **APPROVE** on the approval issue.
6. The approval comment automatically publishes the selected AI image concept and uploaded video as four separate posts: Instagram image, Instagram Reel, Facebook image and Facebook video. Each post uses its own generated caption. The workflow then posts a receipt and closes the approval issue.

## Local open-source text model fallback

- The Campaign Assets workflow downloads the public Apache-2.0 Qwen2.5-1.5B-Instruct GGUF Q4_K_M model from Hugging Face when it is not already cached. The quantized file is about 1.12 GB.
- The model is cached by GitHub Actions and is not committed into this repository. No Hugging Face token is needed for this public model.
- The workflow attempts to install the optional CPU-only llama.cpp Python runtime. If the runtime or model download is unavailable, agents continue to Gemini/Groq where configured and then use local Python templates.
- Qwen is a text model, not an image-generation or image-vision model. Cloudflare FLUX remains responsible for image generation; image inspection still uses a vision-capable hosted provider when available, with a conservative no-vision video-prompt fallback.
- Small local models can produce weaker copy or analysis than larger hosted models. The workflow preserves factuality checks and requires human review; local inference does not guarantee zero failures.

## Free and open-source image-generation engines

These are software projects you can run without paying a per-image API fee. **They do not provide free hosted GPU compute**: you need a compatible computer/GPU or your own server, and model-weight licences/terms still apply.

- [stable-diffusion.cpp](https://github.com/leejet/stable-diffusion.cpp) — MIT-licensed C/C++ engine; supports Qwen Image / Qwen Image 2.1 and image editing, plus SD/SDXL/FLUX families. This project now has an optional reference-image edit adapter using its OpenAI-compatible `/v1/images/edits` endpoint. Set the GitHub Actions secret `SDCPP_BASE_URL` to a reachable server URL after starting `sd-server` with a compatible model loaded.
- [ComfyUI](https://github.com/Comfy-Org/ComfyUI) — GPL-3.0 modular local API engine; supports Qwen Image, FLUX, Z-Image and many others. Can run offline on your own hardware. A ComfyUI workflow/API adapter is not enabled in this pipeline yet.
- [InvokeAI](https://github.com/invoke-ai/InvokeAI) — Apache-2.0 local creative engine with Qwen Image, SDXL and FLUX support. Runs on your own compatible hardware; not a free hosted API.
- [Fooocus](https://github.com/lllyasviel/Fooocus) — GPL-3.0 local image-generation UI focused on prompt-based generation; hardware and model requirements apply.

The Campaign Assets workflow runs on GitHub-hosted runners, which do not provide a guaranteed GPU. Do not install/download multi-gigabyte diffusion weights in every scheduled run; connect a persistent self-hosted GPU server instead. No repository can make GPU inference unlimited and free by itself.

## What still requires you

- Generate the video externally from the supplied prompt and upload it on the upload page.
- Give the final approval by commenting **APPROVE** on the campaign approval issue.

## Important verification limits

- Markaz's private checkout is not accessible through the public product listing. The automation does not claim COD is verified and instructs the copywriter not to promise COD or unverified payment/delivery terms. Check stock, final price and payment options before approval.
- Public Markaz Shop pages are snapshots. Stock and price can change.
- AI image concepts may change product details. Compare them with the original supplier photos before approval.
- The researcher uses public category pages, Google Search grounding, Google Trends RSS and Google News RSS; it cannot exhaustively search the entire internet or private social analytics.
- Video rendering remains external; this repository creates the prompt and automatically handles the uploaded result afterwards.
- Publishing requires the existing Meta secrets and appropriate Instagram/Facebook permissions. GitHub Actions, Gemini, Cloudflare, Cloudinary and Meta have independent quotas/terms; unlimited free use is not guaranteed.

## Required GitHub Actions secrets

- `GEMINI_API_KEY`
- `CLOUDFLARE_ACCOUNT_ID`
- `CLOUDFLARE_API_TOKEN`
- `CLOUDINARY_CLOUD_NAME`
- `CLOUDINARY_API_KEY`
- `CLOUDINARY_API_SECRET`
- `META_PAGE_ACCESS_TOKEN`
- `META_PAGE_ID`
- `META_IG_USER_ID`

Optional variable: `META_GRAPH_API_VERSION` (default `v27.0`).

## One-time setup already used by this project

- Configure the restricted unsigned Cloudinary video preset `click_collect_manual_video` once.
- GitHub Pages must use **GitHub Actions** as its build source for the upload page.
- The Cloudinary upload page enforces a 100 MB browser-side limit. The preset does not enforce a server-side per-preset size cap.
- GitHub Actions schedule events can be delayed by GitHub; 2:00 PM Pakistan time is the requested schedule, not a guaranteed exact start second.

## Validation

CI compiles Python and tests repository contracts/workflow YAML. A green CI run does not verify external API access, Markaz stock/COD, image fidelity or successful Meta publication.
