# Saves DOMPilot.pptx as DOMPilot.pdf (static backup) using the installed PowerPoint.
$deck = "D:\re-light\minor-project\presentation\DOMPilot.pptx"
$pdf = "D:\re-light\minor-project\presentation\DOMPilot.pdf"
$app = New-Object -ComObject PowerPoint.Application
$pres = $app.Presentations.Open($deck, $true, $false, $false)
$pres.SaveAs($pdf, 32)   # 32 = ppSaveAsPDF
$pres.Close()
$app.Quit()
Write-Output "wrote $pdf"
