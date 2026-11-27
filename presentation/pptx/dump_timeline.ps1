# Prints PowerPoint's parsed animation sequence for the given slide numbers.
# Usage: powershell -File dump_timeline.ps1 5 6 12
$deck = "D:\re-light\minor-project\presentation\DOMPilot.pptx"
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open($deck, $true, $false, $false)
$trig = @{1="onClick"; 2="withPrev"; 3="afterPrev"}
foreach ($n in $args) {
  $s = $pres.Slides.Item([int]$n)
  Write-Output ("--- slide " + $n)
  foreach ($e in $s.TimeLine.MainSequence) {
    Write-Output ("  " + $e.Index.ToString().PadLeft(2) + " " + $trig[[int]$e.Timing.TriggerType].PadRight(10) + " delay=" + $e.Timing.TriggerDelayTime + " dur=" + $e.Timing.Duration + " type=" + $e.EffectType + " -> " + $e.Shape.Name)
  }
}
$pres.Close()
$app.Quit()
