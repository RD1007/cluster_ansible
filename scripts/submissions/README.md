# Submission scripts (HPL, HPL-MxP)

Produce the files `instructions.md` asks for. Full documentation:
[docs/30-benchmark-submissions.md](../../docs/30-benchmark-submissions.md).

| Script | Writes |
|---|---|
| `cert-hpl.run N` | `cert-N-hpl.{input,rslts,tstamps,run}`: AMD Zen HPL, cxl05+cxl07, N=400128 NB=384 2×2 |
| `collect-config.sh N` | `cert-N-configuration.txt` (needs `PEAK_WATTS`; `CLUSTER_NAME` defaults to Team Phoenix) |
| `cert-hplmxp.run N` | `cert-N-hplmxp.{input,rslts,tstamps,run}`: cxl07, N=284672 NB=2048 2×2 FP16 |

```bash
mkdir -p ~/submissions/run-1 && cd ~/submissions/run-1     # shared dir, same path on every node
bash ~/cluster_ansible/scripts/submissions/cert-hpl.run 1
PEAK_WATTS=... bash ~/cluster_ansible/scripts/submissions/collect-config.sh 1
bash ~/cluster_ansible/scripts/submissions/cert-hplmxp.run 1    # from cxl07
```

Not yet run on the cluster. Check validity before submitting (docs/30, "Checks").
