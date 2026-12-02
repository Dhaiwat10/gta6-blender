"""Find where the bass line comes in. Input: mono float32 raw PCM at 44.1 kHz.

Splits the signal into bands with an FFT brick-wall filter and prints the level of each band over
time, then the first moment the bass band (35-160 Hz) rises and stays up.
Run isolated:  python3.13 -I audio_bass_onset.py first100_mono.f32
"""
import sys
import numpy as np

SR = 44100
x = np.fromfile(sys.argv[1], dtype=np.float32).astype(np.float64)
n = len(x)
X = np.fft.rfft(x)
fr = np.fft.rfftfreq(n, 1 / SR)


def band(lo, hi):
    Y = X.copy()
    Y[(fr < lo) | (fr >= hi)] = 0
    return np.fft.irfft(Y, n)


def env(sig, hop):
    m = len(sig) // hop
    return np.sqrt((sig[:m * hop].reshape(m, hop) ** 2).mean(axis=1))


def db(v):
    return 20 * np.log10(np.maximum(v, 1e-7))


bands = {"sub+bass 35-160": band(35, 160), "low-mid 160-500": band(160, 500),
         "mid 500-4k": band(500, 4000), "high 4k+": band(4000, 22050)}
hop = SR // 2
print("level per half second, dBFS (first 60 s)")
print("  t     " + "  ".join(f"{k:>16s}" for k in bands) + "   full")
E = {k: env(v, hop) for k, v in bands.items()}
Ef = env(x, hop)
for i in range(min(120, len(Ef))):
    print(f"{i * 0.5:5.1f}  " + "  ".join(f"{db(E[k][i]):16.1f}" for k in bands) + f"  {db(Ef[i]):6.1f}")

# fine search on the bass band
b = bands["sub+bass 35-160"]
hop2 = 441                               # 10 ms
e = env(b, hop2)
ref = np.percentile(e, 95)
print(f"\nbass band: 95th percentile level {db(ref):.1f} dBFS")
for frac in (0.1, 0.2, 0.35):
    thr = ref * frac
    above = e > thr
    win = 150                            # 1.5 s
    found = None
    for i in range(len(e) - win):
        if above[i] and above[i:i + win].mean() > 0.6:
            found = i
            break
    print(f"  first sustained rise above {int(frac * 100)} % of that level: "
          + ("none" if found is None else f"{found * hop2 / SR:.2f} s"))
