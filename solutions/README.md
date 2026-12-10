# Scientific reference workflows (v0.8.1)

Eight executable synthetic reference cases, not field-validated engineering solutions. They run in a dedicated CPython 3.11 Linux environment and do not access proprietary data or execute user-submitted code.

| ID | Reference acceptance |
|---|---|
| las_triple_combo | Read LAS with missing values and generate a three-track plot |
| segy_slices | Round-trip a regular SEG-Y cube with exact amplitudes and time/geometry; plot orthogonal slices |
| facies_classification | Well-grouped CV, fold-local imputation, three-class macro F1 >= 0.95 on separable synthetic logs |
| permeability_regression | Well-grouped log-domain regression against a noiseless synthetic core law |
| spectral_decomposition | Recover known 25 and 50 Hz tones with STFT |
| volumetrics | 400,000 m3 GRV and 40,000 sm3 STOIIP, reconcile linear area-depth integration |
| heat_in_place | 252.6 PJ sensible stored heat (not recoverable heat or power) |
| water_saturation | Recover constructed clean-formation Archie saturation values |

## Reproduce

From a clean checkout of the source commit listed in the evidence manifest:

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: -r solutions/requirements.txt
python -m pip check
python solutions/run_validation.py --output solution_outputs
# Or run just one case:
python solutions/run_validation.py --only volumetrics --output solution_outputs
```

Do not use Python's optimization flag (-O); assertions are part of the acceptance checks. The runner generates fixtures locally, prints metrics and writes artifacts. No external download of scientific data is required. Do not treat synthetic performance as a real-field accuracy estimate.

CI publishes `docs/data/validated_solutions.json` only after all acceptance checks pass. Each record includes its tested revision, hashes, environment, measured metrics, criteria and limitations. A prior published report remains evidence of the recorded commit, not evidence of later source changes. The linked Actions run holds generated synthetic artifacts. Dependency pins are version locks, not hash-locked supply-chain attestation.

These are reference implementations authored for PetroTechRadar. They use pinned third-party packages without copying their code; check the project and dependency licences before redistribution.
