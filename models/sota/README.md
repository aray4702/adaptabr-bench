# Models for the reproduction benchmarks

- `pensieve_ppo_actor.npz`: the pretrained actor of
  [Pensieve-PPO](https://github.com/godka/Pensieve-PPO) (torch branch, commit
  a1b2579), loaded with PyTorch's weights-only loader and converted to NumPy
  arrays without changes. Redistributed under the licence below.
- `pensieve_ours_bench.npz`, `pensieve_ours_bench_tuned.npz`: this bench's
  Pensieve policy trained on the Pensieve benchmark's training traces
  (`train_pensieve --bench pensieve`), MIT like the rest of the repository.
- `pensieve_ppo_ours_s0.npz`, `_s1`, `_s2`: Pensieve-PPO's recipe retrained
  from scratch here (`abrbench.sota.train_pensieve_ppo`, seeds 0–2), the
  checkpoint chosen on the training traces; same layout as
  `pensieve_ppo_actor.npz`. Trained by this repository, MIT.
- `fugu_ttp_insitu.npz`: Fugu's transmission-time predictor, trained here on
  packet-level testbed sessions (`abrbench.sota.fugu_insitu --train`), round 2
  (195 sessions, including 39 played by round-1 Fugu), MIT.
- `fugu_ttp_insitu_r1.npz`: the round-1 predictor (156 sessions played by
  rule-based algorithms), kept for the round comparison in
  `results/fugu_insitu.md`, MIT.

## Pensieve-PPO licence

```
BSD 2-Clause License

Copyright (c) 2018, Kevin Spiteri
All rights reserved.

Redistribution and use in source and binary forms, with or without
modification, are permitted provided that the following conditions are met:

* Redistributions of source code must retain the above copyright notice, this
  list of conditions and the following disclaimer.

* Redistributions in binary form must reproduce the above copyright notice,
  this list of conditions and the following disclaimer in the documentation
  and/or other materials provided with the distribution.

THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE ARE
DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT HOLDER OR CONTRIBUTORS BE LIABLE
FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL
DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR
SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT LIABILITY,
OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN ANY WAY OUT OF THE USE
OF THIS SOFTWARE, EVEN IF ADVISED OF THE POSSIBILITY OF SUCH DAMAGE.
```
