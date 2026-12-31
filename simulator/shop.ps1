param([string]$Train)
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$base = Join-Path $PSScriptRoot '../ok_tasks/wwduel/numeric'
$files = @('Duel.cs','Policy.cs','Rollout.cs','Forecast.cs','Race.cs') | ForEach-Object { Join-Path $base $_ }
$files += Join-Path $PSScriptRoot 'ShopPolicy.cs'
$files += Join-Path $PSScriptRoot 'GrayPlan.cs'
$files += Join-Path $PSScriptRoot 'ElixirPlan.cs'
if ($Train) {
    $files += Join-Path $PSScriptRoot 'Endgame.cs'
    $files += Join-Path $PSScriptRoot 'ShopTrainer.cs'
}
Add-Type -Path $files -CompilerOptions '/optimize+'
if ($Train) {
    [DuelLab.Lab]::FitShop($Train)
} else {
    [DuelLab.Lab]::RacePath((Join-Path $base 'race.bin.gz'))
    [DuelLab.Lab]::ShopPath($PSScriptRoot)
    [DuelLab.Lab]::LoadDecision((Join-Path $base 'decision.json.gz'))
    [DuelLab.Lab]::Serve()
}
