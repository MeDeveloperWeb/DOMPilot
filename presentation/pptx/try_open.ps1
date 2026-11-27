# Tries to open each given .pptx in PowerPoint and reports success/failure.
# Usage: powershell -File try_open.ps1 a.pptx b.pptx
$app = New-Object -ComObject PowerPoint.Application
foreach ($f in $args) {
  try {
    $pres = $app.Presentations.Open($f, $true, $false, $true)
    Write-Output ("OK   " + $f + " slides=" + $pres.Slides.Count)
    $pres.Close()
  } catch {
    Write-Output ("FAIL " + $f + " : " + $_.Exception.Message)
  }
}
$app.Quit()
