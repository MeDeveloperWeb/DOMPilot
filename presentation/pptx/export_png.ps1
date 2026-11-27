# Renders every slide of DOMPilot.pptx to PNG using the installed PowerPoint, and
# prints animation + transition counts per slide. Usage: powershell -File export_png.ps1
$deck = "D:\re-light\minor-project\presentation\DOMPilot.pptx"
$out = "D:\re-light\minor-project\presentation\qa"
New-Item -ItemType Directory -Force -Path $out | Out-Null
Get-ChildItem $out -Filter *.PNG | Remove-Item -Force
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open($deck, $true, $false, $false)
$pres.Export($out, "PNG", 1600, 900)
Write-Output ("slides: " + $pres.Slides.Count)
foreach ($s in $pres.Slides) {
  Write-Output ("slide " + $s.SlideIndex + " anims=" + $s.TimeLine.MainSequence.Count + " transition=" + $s.SlideShowTransition.EntryEffect)
}
$pres.Close()
$app.Quit()
