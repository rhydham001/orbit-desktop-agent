New-Item -ItemType Directory -Force -Path benchmarks | Out-Null
Add-Type -AssemblyName System.Speech
$synth=[System.Speech.Synthesis.SpeechSynthesizer]::new()
$i=0
foreach ($phrase in @('scroll down','scroll up','zoom in','zoom out','press tab','next tab','go back','open notepad','launch calculator','make this page bigger','bring up the calculator please','open visual studio code','previous tab','go forward','read screen','press escape')){
    $synth.SetOutputToWaveFile((Join-Path (Get-Location) "benchmarks\$i.wav"))
    $synth.Speak($phrase)
    $synth.SetOutputToNull()
    $i++
}
$synth.Dispose()
