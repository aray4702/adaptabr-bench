# Belgium 4G/LTE bandwidth logs

- Source: Ghent University IDLab, https://users.ugent.be/~jvdrhoof/dataset-4g/
- File: `logs_all.zip`, 392,823 bytes, downloaded 2026-12-21,
  SHA-256 `1e5a6d0d2720341baaf5843a1e9962e5e5299746e71034255e2ecd2135d09732`
- Contents: 40 logs (`raw/report_<mode>_<n>.log`), 166–763 s each, recorded
  2015-12-16 to 2016-02-04 around Ghent on foot, bicycle, bus, tram, train and car.
- Format: `<epoch ms> <ms since start> <lat> <lon> <bytes since last line> <ms since last line>`.
- Citation requested by the authors: J. van der Hooft, S. Petrangeli, T. Wauters,
  R. Huysegems, P. Rondao Alface, T. Bostoen and F. De Turck, "HTTP/2-Based
  Adaptive Streaming of HEVC Video over 4G/LTE Networks", IEEE Communications
  Letters.

## Getting the data

The logs are not redistributed here (the dataset's licence is not stated, and
each line includes GPS coordinates). Download and verify them with:

```sh
python3 scripts/fetch_belgium_4g.py
```

## How the bench uses it

`abrbench.traces.ghent_4g_traces()` loads every log as a bandwidth trace
(bytes × 8 / interval). Bandwidth is multiplied by **0.1** by default: the raw
logs average 14–60 Mbps, far above the 4.3 Mbps top of the MVP bitrate ladder,
so unscaled every algorithm would sit at the top quality. Scaling keeps each
trace's shape and its outages (zero-throughput intervals); scaled means are
1.4–6.0 Mbps. Results on these traces are therefore "4G dynamics at a lower
level", not 4G as measured.
