# Competition compatibility and release checklist

**The entry is not ready for submission.** The entry still targets only `google-cloud/gemini-4-neon`. No competition data, credentials, hidden tests, private references or generated substitutes for official artifacts are included.

## Contract checked

Reviewed the [competition](https://www.kaggle.com/competitions/physical-engineerings-last-exam), [official rules](https://www.kaggle.com/competitions/physical-engineerings-last-exam/rules), [evaluation](https://www.kaggle.com/competitions/physical-engineerings-last-exam/overview/evaluation), submission requirements and timeline through the public Kaggle API on 28 December 2026. The page listed **5 January 2027 at 23:59 UTC** as the deadline, subject to change. Review the live pages before acting. Google's [current kit](https://github.com/google-research/ple/tree/40357c967e22240509792623c54ffd4a61e044d3) lists 12 sponsored models, while Kaggle includes older counts of 8 and 11. Both explicitly include Neon. This project's sole Stage 2 selection is Neon. The rules allow other sponsored choices.

* One team submission, at most five members. Observe eligibility, registration, team and original-work conditions. Competition data is for competition use only. Do not privately share competition code or data outside the team. Check any demonstration or publication against the current terms.
* A private entry needs the ple-submission GitHub App for evaluation, and Kaggle requires publication at competition close. Neither installation nor publication was performed. Do not change visibility without the owner's approval. Review licensing obligations including Apache-2.0 for this software and CC BY 4.0 for winning documentation and writeup.
* Stage 1 requires a submitted writeup of at most 2,000 words, project link, full 40-character commit, cover image, architecture diagram, score-versus-cost plot and dev failure breakdown. The rubric assigns 25 points each to insight and engineering reasoning, 15 to generalizability, 20 to efficiency and 15 to clarity. Evaluate at least two models on public dev for cross-model evidence. Document judge configuration. The existing draft is incomplete.
* The top 100 can advance. Stage 2 runs three trials on each of 56 hidden tasks. Prize eligibility includes a minimum mean 0.138 and the performance-cost Pareto condition. For applicable constraint/objective items Google describes a score of 0.4p + 0.6G O′. Here p is constraint fraction, G is one only if all hard constraints pass, and O′ is the normalized clipped objective improvement. Some tasks instead use rubric or mixed grading. Missing public-dev results score zero when an otherwise valid export is graded.
* The root manifest, harness.py, serve.py, taskbridge.py, Apache license, runtime requirements and original tests remain unchanged. The builder installs under /opt/harness with uv and Python 3.12. Serve binds the injected PORT on all interfaces. The version-1 WebSocket protocol uses up to six concurrent requests here, below the limit of eight. The service receives 2 CPUs, 4 GB RAM, a read-only root, 1 GB each for tmp and home and up to six hours per task. Build limit is 30 minutes and 2 GiB compressed. Keep model calls on the injected proxy only. No external web, provider-hosted tools or additional models are used by the entry.

## Public validation

Use sibling directories named `google-ple` and `SpecTrace` on Linux or WSL2. Start in the parent directory. Skip the first clone command if you already have a [SpecTrace checkout](https://github.com/AtharvPS13/SpecTrace). The manifest keeps the original competition entry ID `ple-evidence-engineer`.

```bash
git clone https://github.com/AtharvPS13/SpecTrace.git SpecTrace
git clone https://github.com/google-research/ple.git google-ple
git -C google-ple checkout 40357c967e22240509792623c54ffd4a61e044d3
cd google-ple
uv run python -m kit validate ../SpecTrace
uv run python -m kit models
uv run python -m kit artifacts ../SpecTrace --json
uv run python -m kit build ../SpecTrace
```

The committed experiment reports under evaluation/results/ are synthetic. Only `eval/run.py` writes a genuine unpacked artifacts/ tree, including manifest.json and task files. Preserve it byte-for-byte. Limits include 512 MiB and 10,000 files overall, 256 MiB and 2,000 files per task, 95 MiB per deliverable and 1 GiB repository including history. Avoid symlinks and Git LFS. The kit refuses absent or entirely unusable artifacts. It can warn about missing tasks or digest mismatches. Never read committed artifacts from the harness. Preserve the exporter-generated .gitattributes.

## Authorized future evaluation on Azure or Linux

A provisioned Linux x86-64 host with a local Docker daemon is required for the full kit. A Windows laptop need only use WSL2 for development. On an **already authorized** Azure Linux VM, SSH into the VM, clone the two repositories there, use local Docker on that VM and run the commands there. A remote DOCKER_HOST is unsupported. Plan at least six CPUs and 16.25 GB for one largest dev trial plus overhead, sufficient disk for the world images, and a cost and shutdown plan. Docker, network, storage, GPU, judge and model charges can apply. No Azure resources were created.

After separate approval, accept the Hugging Face dataset terms and set a read token. Supply model proxy and judge settings in google-ple/local.env outside this project, following [Google's model guide](https://github.com/google-research/ple/blob/40357c9/docs/models.md). A reachable local judge can be configured for the dev set. Use `MODEL_PROXY_URL`, `MODEL_PROXY_KEY`, `HF_TOKEN` and optional `JUDGE_BASE_URL`, `JUDGE_API_KEY`, `JUDGE_MODEL` only on that host. Never commit secrets. See the [public evaluation guide](https://github.com/google-research/ple/blob/40357c9/eval/README.md).

```bash
# Requires prior authorization for compute and any inference costs.
uv tool install harbor==0.20.0 --with websockets
uv run python -m kit check ../SpecTrace --env-file local.env --cancel-test
uv run python eval/run.py ../SpecTrace --env-file local.env --trials 1 --no-export --tasks engineers-estimate-check
# Only after freezing code and approving generation of real dev outputs
uv run python eval/run.py ../SpecTrace --env-file local.env --trials 1
uv run python -m kit artifacts ../SpecTrace
```

Review outputs and provenance before committing the complete export with its harness. Repeat kit check on the clean commit and require the actual “ready to submit” message. Confirm model selection, digest, final SHA, app access and writeup figures. No command here submits to Kaggle.

## Checks executed for the evaluation and reliability update

| Check | Observed outcome |
|---|---|
| Official kit validate and models | Entry ple-evidence-engineer parsed successfully. Google Cloud Gemini 4 Neon is listed. Egress is none |
| File stage invoked separately | Google’s Checker._files with build.stage passed all 125 files on a clean commit. This checks Git state, file structure and the kit’s key patterns. The full checker still requires credentials |
| Official kit artifacts | [Machine-readable report](../evaluation/results/quality/kit-artifacts.json) returned accepted=false, absent=true, 0 OK and 29 missing. No substitute exports were created |
| Official kit check --cancel-test and check --no-smoke | Both passed manifest parsing then stopped at the model stage because MODEL_PROXY_URL and MODEL_PROXY_KEY were absent. The official server, cancellation, MCP and model smoke stages did not run |
| Unmodified kit build | The default Docker build first failed fetching Debian packages. With the host proxy configured, curl rejected the cloud proxy certificate while installing the toolchain. This environment did not complete an unmodified kit build |
| Isolated diagnostic | A disposable copy of the builder added the cloud certificate to its trust store and enabled system certificates for uv. TLS verification stayed enabled. The unchanged entry install and serve commands produced a 151 MiB bundle and a Docker image. A read-only, network-isolated container imported the controller, opened port 8765 and answered a loopback WebSocket handshake and ping. There was no task or model call |

The certificate, proxy configuration, kit copy and image are outside the project. The official checkout is unchanged. The diagnostic establishes that the entry can install and listen in this adapted environment. It does not satisfy the official smoke tests. No valid dataset token, model proxy, judge access or live competition outputs were available. Windows, Colab and Azure instructions are guidance only.
