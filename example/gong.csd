<CsoundSynthesizer>
<CsOptions>
</CsOptions>
<CsInstruments>
sr = 48000
ksmps = 32
nchnls = 1
0dbfs = 1
instr 1
  iFrequency = $frequency_hz
  aRing expon 0.35, p3, 0.0001
  aStrike expon 0.10, p3 * 0.24, 0.00001
  aFund oscili aRing, iFrequency
  aPart oscili aRing * 0.34, 1.497 * iFrequency
  aTop oscili aStrike, 2.71 * iFrequency
  out aFund + aPart + aTop
endin
</CsInstruments>
<CsScore>
i 1 0 $duration_seconds
</CsScore>
</CsoundSynthesizer>
