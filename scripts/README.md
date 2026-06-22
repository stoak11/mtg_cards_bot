# Scripts (engine)

| Script | Role |
|--------|------|
| `build_better_prompts_v3.py` | Build DALL-E prompts from card CSV |
| `prepare_jobs_csv.py` | Card CSV + prompts → jobs file |
| `compile_jobs_from_catalog.py` | Merge prompt catalog into jobs |
| `filter_vip_jobs.py` | Filter jobs to VIP cards only |
| `generate_images.py` | DALL-E 3 text-to-image |
| `generate_images_with_refs.py` | VIP cards via OpenAI images.edit |
| `resize_to_card_format.py` | Crop/resize art for FuncardMaker |
| `resize_exact_magic_size.py` | Exact 488×680 pre-upload size |
| `resize_for_mpc.py` | Upscale exports for MPC print |
| `prepare_mpc_order.py` | Generate MPC Autofill XML |
| `analyze_vip_refs.py` | Inspect VIP reference photos |
| `auto_pipeline_vip.py` | Post-gen resize + optional render |
| `config_quality_set.py` | Quality-set path helpers |
| `inspect_funcardmaker_crop.py` | Debug FuncardMaker art window |

Edition-specific batch scripts are kept locally only (not in this public repo).
