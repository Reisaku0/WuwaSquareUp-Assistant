"""Learn a continuation table for the no-emblem fight from this model alone."""
from engine import *
from stages import K

def build():
    cmd=r"""$ErrorActionPreference='Stop'
    $src='../ok_tasks/wwduel/numeric'
    $files=@('Duel.cs','Policy.cs','Rollout.cs','Forecast.cs','Race.cs') | ForEach-Object { Join-Path $src $_ }
    Add-Type -Path ($files+@('Endgame.cs')) -CompilerOptions '/optimize+'
    [DuelLab.Lab]::Fit((Join-Path $src 'race.bin.gz'))"""
    env=dict(os.environ,POWERSHELL_TELEMETRY_OPTOUT='1',POWERSHELL_UPDATECHECK='Off')
    lines=[dict(**packet(),threads=1),job(60,7,K,1,1,0)]
    subprocess.run(['pwsh','-NoProfile','-NonInteractive','-Command',cmd],cwd=HERE,
                   input=''.join(json.dumps(x)+'\n' for x in lines).encode(),env=env,check=True)
if __name__=='__main__':build()
