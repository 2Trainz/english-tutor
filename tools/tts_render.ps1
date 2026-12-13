# Render English text to a wav with Windows' built-in voice (System.Speech). Used by speech.py.
param([string]$TextFile, [string]$OutFile, [int]$Rate = 0, [string]$Voice = "")
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$en = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like "en-*" }
if ($Voice -ne "") { $en = $en | Where-Object { $_.VoiceInfo.Name -like "*$Voice*" } }
if (-not $en) { exit 2 }
$s.SelectVoice(($en | Select-Object -First 1).VoiceInfo.Name)
$s.Rate = $Rate
$text = [System.IO.File]::ReadAllText($TextFile, [System.Text.Encoding]::UTF8)
$s.SetOutputToWaveFile($OutFile)
$s.Speak($text)
$s.Dispose()
