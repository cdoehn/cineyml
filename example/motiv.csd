<CsoundSynthesizer>
<CsOptions>
</CsOptions>
<CsInstruments>
sr = 48000
ksmps = 32
nchnls = 1
0dbfs = 1
instr 1
  kStep phasor $tempo_bpm / 240
  kTone = (kStep < 0.25 ? 220 : (kStep < 0.5 ? 261.63 : (kStep < 0.75 ? 329.63 : 246.94)))
  kPulse = sin(3.14159265 * frac(kStep * 4))
  aFade linseg 0, 0.15, 1, p3 - 0.45, 1, 0.3, 0
  aBody oscili kPulse * 0.18, kTone
  aHarm oscili kPulse * 0.045, kTone * 2
  out aFade * (aBody + aHarm)
endin
</CsInstruments>
<CsScore>
i 1 0 $duration_seconds
</CsScore>
</CsoundSynthesizer>
