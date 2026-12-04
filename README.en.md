[日本語](https://github.com/tittiesmyluv/layerctl/blob/main/README.md) | English

# layerctl

![ci](https://github.com/tittiesmyluv/layerctl/actions/workflows/ci.yml/badge.svg)
[![PyPI](https://img.shields.io/pypi/v/layerctl)](https://pypi.org/project/layerctl/)

**layerctl** classifies every package on a non-root Android device into seven standby
layers, and applies only the difference between the will (`layers.tsv`) and the observed
state (`layers.observed.tsv`). Layer changes and cache sweeping (`am kill-all`) are
measured in separate stages, and the effects are reported as numbers.

**Who it's for**: people who want better battery discipline without rooting, and who
do not want to hand the whole device to bulk uninstallers.

**What it isn't**: it does not repair an existing su setup. It is **not a Canta/UAD
replacement** — the individual operations overlap with existing tools, and the value is
in the model ([Existing tools](https://github.com/tittiesmyluv/layerctl/blob/main/README.en.md#existing-tools)). Layer `D` needs root, so on a non-root
shell it is display-only.

The pages under `docs/` are written in Japanese.

![layerctl dashboard](https://raw.githubusercontent.com/tittiesmyluv/layerctl/main/assets/dashboard.svg)

## Seed first

The bundled `layers.tsv` carries UAD-derived generic defaults. It knows nothing about
your device. `snapshot` → `seed` is the real procedure: it promotes your observed state
into the will.

Without seeding, `diff` lists 372 packages that are in no will, plus 222 uninstalled —
598 rows in total (measured 2026-12-04). That reads as breakage but means *will not
defined*; `seed` collapses it to zero. `plan` filters to installed packages, so it
stays safe before seeding too.

## The layer model

| Layer | Name | Meaning | Command applied | Persistence |
|---|---|---|---|---|
| 0 | untouchable | protected / Doze whitelist | `dumpsys deviceidle whitelist +` | persists |
| A | daily | daily drivers, restrictions lifted | `appops allow` + bucket back to `working_set` | volatile |
| B1 | throttled | delayed notifications tolerated | `appops ignore` + `bucket restricted` | volatile |
| B2 | frequent | notifications kept | `appops allow` + `bucket frequent` | volatile |
| C1 | dead | disabled | `pm disable-user --user 0` | persists |
| C2 | pinned | cannot be killed, so restrained | `appops ignore` + `bucket restricted` | volatile |
| D | greyout | out of reach (root required) | — | excluded |

`0` and `C1` are written through `pm disable-user` and the doze whitelist, so nothing
rewrites them except an OTA. `A`, `B1`, `B2` and `C2` ride standby buckets, which the
system rewrites on prediction, timeout and usage detection. `--reapply` is therefore a
restatement, not a convergence: a few residuals are expected to oscillate.

`D` emits no commands on a non-root shell. It counts in the model but stays out of
`plan`.

## Gains, measured in two stages

A non-root shell cannot read LMKD logs, so before/after deltas around `apply` are the
only evidence. Mixing layer commands and `am kill-all` in one measurement destroys the
attribution, so `apply` runs two stages by default:

1. layer commands only → measure (the effect of layer changes)
2. `am kill-all` → measure (the effect of the sweep)

Measured layer-command-only runs:

| Device | RAM | Free | procs | Commands | MemAvailable | SwapFree |
|---|---|---|---|---|---|---|
| Pixel 6 Pro | 12.0 GB | 68% | 700 | am 14 | −40.9 / −3.2 / −1.7 MB | ±0 |
| AQUOS wish3 | 3.6 GB | 28% | 1257 | pm 167 others | +70.4 MB | +316.3 MB |
| Galaxy A25 | 3.5 GB | 25% | 827 | am 18 / pm 2 | +36.5 MB | −60.2 MB |

Only wish3, carrying 167 `pm disable-user` entries, shows a clear gain (+70.4 MB). A25
gains +36.5 MB with two `pm` entries; the Pixel loses −40.9 MB with none. Within ±40 MB
the direction is not stable. Layer commands are not a "free memory" tool — their job is
changing future behaviour, not freeing pages now.

`am kill-all` is a different animal: a large first hit (**+1211.7 MB** on Pixel 6 Pro),
then decay — median +1.6 MB after convergence, worst swing down to −337.2 MB (wish3).
Full tables and old measurements: [docs/measurements.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/measurements.md).

## Existing tools

Every individual operation exists elsewhere; the mapping is in
[docs/comparison.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/comparison.md). What does not exist elsewhere is the model:

| Property | Existing tools | layerctl |
|---|---|---|
| An explicit will covering every package to layers | — | `layers.tsv` |
| Will and observation kept apart | — | `layers.observed.tsv` |
| Applying only the difference | — | `plan` / `apply` |
| Effect reported as measurements | — | two-stage `apply` |
| Device-specific data chased out of code | — | `layerctl.profiles/` + `QUIRKS` |
| Transports treated as equivalent | one hard-coded path | rish / adb / su |

Off-the-shelf parts, new assembly. Architecture diagram and TUI key bindings are in the
[Japanese README](https://github.com/tittiesmyluv/layerctl/blob/main/README.md).

## Known limits

- Bucket layers (`A`, `B1`, `B2`, `C2`) are volatile — the system writes them back, and
  an OTA additionally resets `appops` (recover with `--reapply`).
- Protected packages (fmm / kgclient / knox.cloudmdm) will not hold `restricted`.
- `layers.tsv` is the will. `snapshot` never touches it; observations land in
  `layers.observed.tsv`.
- Some devices keep rewriting particular packages' buckets. Those are recorded in
  `QUIRKS.no_bucket_hold` (93 found on SC-53F in practice) and the bucket claim is
  waived, so `plan` converges to zero.
- `verify` separates volatile write-backs (normal) from real persistent failures
  (`pm disable-user` / doze whitelist reappearing).
- The will is per-device. `diff` reports the unseeded gap (598 rows above) instead of
  hiding it.

Hardware-measured transport pitfalls are catalogued in [docs/transport.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/transport.md);
read it before touching transports.

## Usage

Needs Android 11+, `python3` (standard library only, zero dependencies), and one
transport: `rish` (Shizuku) on-device, `adb` from USB, or `su` (pin a device with
`ANDROID_SERIAL` when several are attached).

~~~sh
pipx install layerctl
layerctl profile     # show active profile and detected capabilities
layerctl snapshot    # scan current state into layers.observed.tsv (layers.tsv untouched)
layerctl seed        # promote observations into layers.tsv (the will)
layerctl diff        # show only will-vs-observation drift
layerctl plan        # extract differential commands without running them
layerctl apply       # apply the difference; layer stage / kill-all stage measured apart
layerctl verify      # read-back verification of what was applied
layerctl reapply     # restate everything (post-OTA recovery)
layerctl             # TUI (no subcommand)
~~~

Live dashboard: `layerctl-stat`.

### From source (developers)

~~~
git clone https://github.com/tittiesmyluv/layerctl && cd layerctl
./layers profile     # show active profile and detected capabilities
./layers snapshot    # scan current state into layers.observed.tsv (layers.tsv untouched)
./layers seed        # promote observations into layers.tsv (the will)
./layers diff        # show only will-vs-observation drift
./layers plan        # extract differential commands without running them
./layers apply       # apply the difference; layer stage / kill-all stage measured apart
./layers verify      # read-back verification of what was applied
./layers reapply     # restate everything (post-OTA recovery)
./layers             # TUI
~~~

Machine-readable plan: `./layers plan --json`. Sweep-free run: `./layers apply --no-kill`.
External debloat lists: `./layers import f [--as C1 | --dry]`. Live dashboard: `layerctl-stat`.

Porting to another device means filling one file under `src/layerctl/profiles/`; procedure and field
meanings are in [docs/porting.md](https://github.com/tittiesmyluv/layerctl/blob/main/docs/porting.md).

## License

MIT